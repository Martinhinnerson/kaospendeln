Use tcp_client.py to connect to the camera and start gathering coordinates, in the format:
```
(x,y)
(x,y)
(x,y)
...
```

And then use draw_menim.py to draw the coordinates over time. Run the command `manim -pql draw_menim.py ProgressiveTrail` (or `-pqh` for higher resolution) to get an animation of the points over time, using the hard-coded output.csv points.