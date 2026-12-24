// Orthographic hidden-line preview. Coordinates are in Revit internal feet.
// Clip edges against triangle interiors in screen space, then against depth.
// The result stays vector-based at any zoom. No document or UI calls here.
using System;
using System.Collections.Generic;

public sealed class LegendProjection
{
    struct Point : IEquatable<Point>
    {
        public double X, Y, Z;
        public Point(double x, double y, double z) { X = x; Y = y; Z = z; }
        public bool Equals(Point p) { return X == p.X && Y == p.Y && Z == p.Z; }
        public override bool Equals(object obj) { return obj is Point && Equals((Point)obj); }
        public override int GetHashCode()
        {
            unchecked { return ((X.GetHashCode()*397) ^ Y.GetHashCode())*397 ^ Z.GetHashCode(); }
        }
        public Point Project(int view)
        {
            switch (view)
            {
                case -8: return this;
                case -7: return new Point(X, Z, -Y);
                case -6: return new Point(-X, Z, Y);
                case -10: return new Point(-Y, Z, -X);
                case -9: return new Point(Y, Z, X);
                default: return new Point((X+Y)/Math.Sqrt(2), (Y-X+2*Z)/Math.Sqrt(6), (X-Y+Z)/Math.Sqrt(3));
            }
        }
        public static Point operator -(Point a, Point b)
        {
            return new Point(a.X-b.X, a.Y-b.Y, a.Z-b.Z);
        }
        public static double Cross(Point a, Point b) { return a.X*b.Y - b.X*a.Y; }
    }

    struct Triangle
    {
        public Point A, U, V;
        public double Area, Left, Right, Bottom, Top, Near;

        public Triangle(Point a, Point b, Point c)
        {
            A=a; U=b-a; V=c-a;
            Area=Point.Cross(U,V);
            Left=Math.Min(a.X, Math.Min(b.X,c.X));
            Right=Math.Max(a.X, Math.Max(b.X,c.X));
            Bottom=Math.Min(a.Y, Math.Min(b.Y,c.Y));
            Top=Math.Max(a.Y, Math.Max(b.Y,c.Y));
            Near=Math.Max(a.Z, Math.Max(b.Z,c.Z));
        }

        // Restrict parameter t to where the interpolated value is non-negative.
        static bool Clip(double a, double b, ref double lo, ref double hi)
        {
            if (a < 0 && b < 0) return false;
            if (a < 0) lo = Math.Max(lo, a/(a-b));
            if (b < 0) hi = Math.Min(hi, a/(a-b));
            return hi-lo > 1e-9;
        }

        public bool Occludes(Point p, Point q, out double lo, out double hi)
        {
            lo=0; hi=1;
            p=p-A; q=q-A;
            double u=Point.Cross(p,V)/Area, v=Point.Cross(U,p)/Area;
            double s=Point.Cross(q,V)/Area, t=Point.Cross(U,q)/Area;
            const double eps = 1e-9;
            const double bias = 0.00005; // 0.015 mm: keep coplanar edges.
            double da=u*U.Z+v*V.Z-p.Z, db=s*U.Z+t*V.Z-q.Z;
            if (Math.Max(da,db)<=bias) return false;
            return Clip(u+eps,s+eps,ref lo,ref hi)
                && Clip(v+eps,t+eps,ref lo,ref hi)
                && Clip(1-u-v+eps,1-s-t+eps,ref lo,ref hi)
                && Clip(da,db,ref lo,ref hi);
        }
    }

    readonly List<Point> edges = new List<Point>();
    readonly List<Point> faces = new List<Point>();
    readonly List<int> curved = new List<int>();

    public void Edge(double x,double y,double z, double a,double b,double c)
    {
        edges.Add(new Point(x,y,z)); edges.Add(new Point(a,b,c));
    }

    public void Face(double x,double y,double z, double a,double b,double c, double d,double e,double f)
    {
        faces.Add(new Point(x,y,z)); faces.Add(new Point(a,b,c)); faces.Add(new Point(d,e,f));
    }

    public void CurvedFace(double x,double y,double z, double a,double b,double c, double d,double e,double f)
    {
        curved.Add(faces.Count);
        Face(x,y,z,a,b,c,d,e,f);
    }

    // A round housing has no explicit Revit edges along its apparent sides.
    // Keep only mesh edges where the two adjacent facets face opposite ways.
    static void Contour(Dictionary<Tuple<Point,Point>,bool> sides,
                        List<Point> lines, Point a, Point b, bool front)
    {
        if (a.X > b.X || (a.X == b.X && (a.Y > b.Y || (a.Y == b.Y && a.Z > b.Z))))
        {
            var tmp = a; a = b; b = tmp;
        }
        var key = Tuple.Create(a,b);
        bool other;
        if (!sides.TryGetValue(key, out other))
            sides[key] = front;
        else if (front != other)
        {
            lines.Add(a);
            lines.Add(b);
        }
    }

    struct Interval : IComparable<Interval>
    {
        public double Start, End;
        public int CompareTo(Interval other) { return Start.CompareTo(other.Start); }
    }

    static void Add(List<double> result, Point p, Point delta, double lo, double hi)
    {
        if (hi-lo <= 1e-7) return;
        result.Add(p.X+lo*delta.X); result.Add(p.Y+lo*delta.Y);
        result.Add(p.X+hi*delta.X); result.Add(p.Y+hi*delta.Y);
    }

    public double[] Visible(int view)
    {
        var lines = edges;
        if (curved.Count > 0)
        {
            lines = new List<Point>(edges);
            var sides = new Dictionary<Tuple<Point,Point>,bool>();
            foreach (int i in curved)
            {
                var a = faces[i]; var b = faces[i+1]; var c = faces[i+2];
                var p = a.Project(view);
                double area = Point.Cross(b.Project(view)-p, c.Project(view)-p);
                if (Math.Abs(area) <= 1e-12) continue;
                Contour(sides, lines, a,b,area>0);
                Contour(sides, lines, b,c,area>0);
                Contour(sides, lines, c,a,area>0);
            }
        }
        var projected = new List<Triangle>();
        for (int i=0; i<faces.Count; i+=3)
        {
            var tri = new Triangle(faces[i].Project(view), faces[i+1].Project(view), faces[i+2].Project(view));
            if (Math.Abs(tri.Area)>1e-12) projected.Add(tri);
        }
        // Split on the longest projected axis to limit intersection tests on long grilles.
        double xmin=double.MaxValue, xmax=double.MinValue, ymin=xmin, ymax=xmax;
        foreach (var t in projected)
        {
            xmin=Math.Min(xmin,t.Left); xmax=Math.Max(xmax,t.Right);
            ymin=Math.Min(ymin,t.Bottom); ymax=Math.Max(ymax,t.Top);
        }
        bool alongX=xmax-xmin >= ymax-ymin;
        double origin=alongX?xmin:ymin;
        double spacing=Math.Max(1e-6,(alongX?xmax-xmin:ymax-ymin)/64);
        Func<double,int> bin = x => (int)Math.Max(0,Math.Min(63,(x-origin)/spacing));
        var bins = new List<int>[64];
        for (int i=0; i<64; i++) bins[i]=new List<int>();
        for (int i=0; i<projected.Count; i++)
        {
            var t=projected[i];
            int last=bin(alongX?t.Right:t.Top);
            for (int j=bin(alongX?t.Left:t.Bottom); j<=last; j++) bins[j].Add(i);
        }
        var seen=new int[projected.Count];
        var result=new List<double>();
        var spans=new List<Interval>();
        for (int i=0; i<lines.Count; i+=2)
        {
            Point p=lines[i].Project(view), q=lines[i+1].Project(view), delta=q-p;
            if (Math.Abs(delta.X)+Math.Abs(delta.Y)<1e-7) continue;
            double left=Math.Min(p.X,q.X), right=Math.Max(p.X,q.X);
            double bottom=Math.Min(p.Y,q.Y), top=Math.Max(p.Y,q.Y), far=Math.Min(p.Z,q.Z);
            spans.Clear();
            int last=bin(alongX?right:top);
            for (int j=bin(alongX?left:bottom); j<=last; j++)
            {
                foreach (int k in bins[j])
                {
                    if (seen[k]==i+1) continue;
                    seen[k]=i+1;
                    var t=projected[k];
                    if (t.Left>right || t.Right<left || t.Bottom>top || t.Top<bottom || t.Near<=far) continue;
                    double a,b;
                    if (t.Occludes(p,q,out a,out b)) spans.Add(new Interval{Start=a,End=b});
                }
            }
            spans.Sort();
            double cursor=0;
            foreach (var span in spans)
            {
                Add(result,p,delta,cursor,span.Start);
                cursor=Math.Max(cursor,span.End);
            }
            Add(result,p,delta,cursor,1);
        }
        return result.ToArray();
    }
}
