Re-export the walkthrough videos after editing walkthrough.html (needs Node, Python and Microsoft Edge):

  1. Open a terminal in an empty working folder (the frames take about 300 MB).
  2. node D:/Landmark/HIMS/website-mockup/tools/vcap.mjs     -> captures every frame of one run into ./frames (about 70 s)
  3. Copy mp4fix.py next to it, then:
     set SLOW=3 & set BR=6000000 & node D:/Landmark/HIMS/website-mockup/tools/venc.mjs
     -> writes the 5 MP4s into website-mockup/video (about 7 minutes; Edge records H.264, mp4fix sets exact 30 fps)
  JOBS=2 encodes only one file (0 = full, 1..4 = the shorts).
