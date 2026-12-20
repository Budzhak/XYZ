# -*- coding: utf-8 -*-
import os
BUTTON_FILE=os.path.abspath(__file__)
xyz_root=os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(BUTTON_FILE))))
execfile(os.path.join(xyz_root,'lib','xyz_vent_window.py'),globals())
if __name__=='__main__':main()
