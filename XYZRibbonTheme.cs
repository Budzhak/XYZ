// Runtime theme for the XYZ ribbon. Keep the actual pyRevit images for restoration.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Autodesk.Windows;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

public sealed class XYZRibbonTheme
{
    const string Key = "XYZ.Ribbon.Theme";
    static readonly AppDomain Domain = AppDomain.CurrentDomain;
    readonly Dictionary<BitmapSource, BitmapSource> light = new Dictionary<BitmapSource, BitmapSource>();
    readonly Dictionary<BitmapSource, BitmapSource> dark = new Dictionary<BitmapSource, BitmapSource>();
    readonly Dictionary<int, BitmapSource> nativeVent = new Dictionary<int, BitmapSource>();
    string ventFolder;
    bool firstDark;
    WeakReference logo;
    bool stopped, pending;
    Action unhook;
    DispatcherTimer timer;

    public static void Install(object owner, string ventFolder)
    {
        var old = Domain.GetData(Key + ".Stop") as Action;
        if (old != null) old();
        var theme = new XYZRibbonTheme();
        theme.ventFolder = ventFolder;
        theme.firstDark = UIThemeManager.CurrentTheme == UITheme.Dark;
        var ui = owner as UIApplication;
        var controlled = owner as UIControlledApplication;
        if (ui != null) {
            ui.ThemeChanged += theme.Change;
            theme.unhook = delegate { ui.ThemeChanged -= theme.Change; };
        } else if (controlled != null) {
            controlled.ThemeChanged += theme.Change;
            theme.unhook = delegate { controlled.ThemeChanged -= theme.Change; };
        }
        theme.timer = Domain.GetData("db_tab_icon_timer") as DispatcherTimer;
        if (theme.timer != null) theme.timer.Tick += theme.Tick;
        Domain.SetData(Key + ".Stop", new Action(theme.Stop));
        Domain.SetData(Key + ".Refresh", new Action(theme.Refresh));
        theme.Refresh();
    }

    void Change(object sender, ThemeChangedEventArgs args)
    {
        if (stopped || pending) return;
        pending = true;
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Loaded,
            new Action(delegate { pending = false; Refresh(); }));
    }

    void Tick(object sender, EventArgs args) { Refresh(); }

    void Stop()
    {
        stopped = true;
        if (timer != null) timer.Tick -= Tick;
        try { if (unhook != null) unhook(); }
        catch (Exception ex) {
            // Revit may already have released the previous application on Reload.
            Domain.SetData(Key + ".UnhookError", ex.ToString());
        }
        Apply(false, false);
        Domain.SetData(Key + ".Refresh", null);
        Domain.SetData(Key + ".Stop", null);
    }

    public void Refresh()
    {
        if (stopped) return;
        try {
            bool night = UIThemeManager.CurrentTheme == UITheme.Dark;
            bool holiday = Domain.GetData("db_newyear_timers") != null;
            // Holiday outlines own their source images. The tab logo has no outline.
            if (night || dark.Count != 0 || firstDark) Apply(night, holiday);
            Domain.SetData(Key + ".Error", null);
        } catch (Exception ex) {
            Domain.SetData(Key + ".Error", ex.ToString());
        }
    }

    static Image Logo(DependencyObject node)
    {
        var image = node as Image;
        if (image != null && Equals(image.Tag, "db_tab_icon")) return image;
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(node); i++) {
            var match = Logo(VisualTreeHelper.GetChild(node, i));
            if (match != null) return match;
        }
        return null;
    }

    void Apply(bool night, bool holiday)
    {
        var ribbon = ComponentManager.Ribbon;
        if (ribbon == null) return;
        var keep = new HashSet<BitmapSource>();
        var label = logo == null ? null : logo.Target as Image;
        if (label == null || !label.IsLoaded) {
            label = Logo(ribbon);
            if (label != null) logo = new WeakReference(label);
        }
        if (label != null) {
            var src = Choose(label.Source, "db", night, keep);
            if (src != label.Source) label.Source = src;
        }
        foreach (var t in ribbon.Tabs) {
            if (t.Id != "XYZ" && t.Id != "Modify") continue;
            foreach (var panel in t.Panels) {
                var s = panel.Source;
                if (s == null || (t.Id != "XYZ" && s.Id != "XYZ_ctx")) continue;
                Walk(s.Items, night && !holiday, keep);
            }
        }
        // Do not retain obsolete icon sources after pyRevit rebuilt a panel.
        if (keep.Count != dark.Count) {
            foreach (var src in new List<BitmapSource>(dark.Keys)) {
                if (keep.Contains(src)) continue;
                light.Remove(dark[src]);
                dark.Remove(src);
            }
        }
    }

    void Walk(IEnumerable<Autodesk.Windows.RibbonItem> items, bool night, HashSet<BitmapSource> keep)
    {
        foreach (var item in items) {
            string key = item.Id ?? "";
            key = key.Substring(key.LastIndexOf('%') + 1);
            if (key.StartsWith("XYZ_ctx_")) key = key.Substring(8);
            var small = Choose(item.Image, key, night, keep);
            var large = Choose(item.LargeImage, key, night, keep);
            if (small != item.Image) item.Image = small;
            if (large != item.LargeImage) item.LargeImage = large;
            var group = item as RibbonRowPanel;
            if (group != null) Walk(group.Items, night, keep);
            var menu = item as RibbonListButton;
            if (menu != null) Walk(menu.Items, night, keep);
        }
    }

    // pyRevit may start in either theme. ПВУ already supplies a matched pair.
    BitmapSource Vent(BitmapSource source, bool night)
    {
        int id = source.PixelWidth * 2 + (night ? 1 : 0);
        BitmapSource bitmap;
        if (!nativeVent.TryGetValue(id, out bitmap)) {
            var path = System.IO.Path.Combine(ventFolder, night ? "icon.dark.png" : "icon.png");
            if (!System.IO.File.Exists(path)) return source;
            var img = new BitmapImage();
            using (var stream = System.IO.File.OpenRead(path)) {
                img.BeginInit();
                img.CacheOption = BitmapCacheOption.OnLoad;
                img.DecodePixelWidth = source.PixelWidth;
                img.StreamSource = stream;
                img.EndInit();
            }
            img.Freeze();
            bitmap = img;
            nativeVent[id] = bitmap;
        }
        return bitmap;
    }

    ImageSource Choose(ImageSource image, string key, bool night, HashSet<BitmapSource> keep)
    {
        var src = image as BitmapSource;
        if (src == null) return image;
        BitmapSource original;
        if (light.TryGetValue(src, out original)) src = original;
        // Never feed an alternate PNG through the neutral-color transform.
        if (key == "VentUst") {
            if (stopped || night == firstDark) return src;
            if (Domain.GetData("db_newyear_timers") != null) return src;
            var alternate = Vent(src, night);
            if (src != alternate) {
                dark[src] = alternate;
                light[alternate] = src;
                keep.Add(src);
            }
            return alternate;
        }
        if (!night) return src;
        BitmapSource result;
        if (!dark.TryGetValue(src, out result)) {
            result = ForDark(src, key);
            dark[src] = result;
            if (result != src) light[result] = src;
        }
        keep.Add(src);
        return result;
    }

    static byte Byte(int c) { return (byte)Math.Min(255, Math.Max(0, c)); }

    // Work on straight alpha. Never invert the transparent background or recolor status dots.
    public static BitmapSource ForDark(BitmapSource src, string key)
    {
        if (key == "Girlyanda" || key == "Update") return src;
        var input = src.Format == PixelFormats.Bgra32 ? src :
            new FormatConvertedBitmap(src, PixelFormats.Bgra32, null, 0);
        int w = input.PixelWidth, h = input.PixelHeight;
        byte[] pixels = new byte[4*w*h];
        input.CopyPixels(pixels, 4*w, 0);
        bool photo = key == "Export" || key == "Import" || key == "explode";
        bool thin = key == "Align";
        bool mono = key == "db" || key == "Analis" || key == "Replace" || thin;
        for (int i = 0; i < pixels.Length; i += 4) {
            int a = pixels[i+3];
            if (a == 0) continue;
            int b = pixels[i], g = pixels[i+1], r = pixels[i+2];
            int hi = Math.Max(r, Math.Max(g,b)), lo = Math.Min(r, Math.Min(g,b));
            int y = (r*54+g*183+b*19+128)/256;
            if (photo) {
                // Keep shading, lift the dark midtones on photographic icons.
                int lift = (255-y)*(key=="Import"?135:83)/255;
                r+=lift; g+=lift; b+=lift;
            } else if (mono) {
                r=249; g=251; b=255;
                if (thin) pixels[i+3]=Byte((a*15+5)/10);
            } else if (key == "Record" && r > g + 40) {
                r = Math.Max(247,r); g = Math.Max(75,g); b = Math.Max(80,b);
            } else if (key == "Vol" && hi-lo >= 28) {
                continue;
            } else if (g > r+10 && g > b+9) {
                // Preserve the XYZ green hue while separating it from slate.
                int lift = Math.Max(0, 204-g);
                r+=lift*3/5; g+=lift; b+=lift*4/5;
            } else if (hi-lo < 28) {
                // Reverse the neutral ramp, including interior fills, not colored details.
                int t = 248-y*208/255;
                r=t; g=t+3; b=t+7;
            }
            pixels[i]=Byte(b); pixels[i+1]=Byte(g); pixels[i+2]=Byte(r);
        }
        var result = BitmapSource.Create(w,h,src.DpiX,src.DpiY,PixelFormats.Bgra32,null,pixels,4*w);
        result.Freeze();
        return result;
    }
}
