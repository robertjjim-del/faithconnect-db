# -*- coding: utf-8 -*-
"""
Created on Wed May 20 21:57:23 2026

@author: jsharon

In Python 3.3+, a folder without __init__.py can still work as a namespace package, but keeping __init__.py is standard practice and avoids subtle import or tooling/test discovery issues.

You can leave __init__.py as-is. As your app grows, you will add more route files next to auth.py in app\api\ (such as members.py or events.py).

"""

