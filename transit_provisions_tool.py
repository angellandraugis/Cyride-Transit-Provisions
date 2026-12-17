"""
transit_provisions_tool.py - SCRIPT TOOL for transit_provisions.py
Author: Angel Landrau
Email:  alandrau@iastate.edu
Date:   12/9/2026
URP 4560 Final Project 

Overview: runs the transit provisions analysis from a script tool in
Complex_Scripts.atbx. All the analysis code lives in transit_provisions.py
(same folder), which this script imports, so no code is repeated.

Script tool parameters (in this order):
  0  City Boundaries       Feature Layer   Input   Required  (Polygon)
  1  Census Blocks         Feature Layer   Input   Required  (Polygon)
  2  GTFS Zip File         File            Input   Optional  (blank = download from CyRide)
  3  Analysis Day          String          Input   Required  (Value List Monday..Sunday)
  4  Output Feature Class  Feature Class   Output  Required
  5  Walking Distance      Linear Unit     Input   Required  (default 400 Meters)
  6  City Name             String          Input   Required  (default Ames)
"""

import importlib
import os
import sys

import arcpy

# Find transit_provisions.py in the same folder as this tool script
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transit_provisions
importlib.reload(transit_provisions)   # pick up edits without restarting ArcGIS Pro

if __name__ == '__main__':
    transit_provisions.RUNNING_AS_TOOL = True
    result = transit_provisions.run(arcpy.GetParameterAsText(0),   # city boundaries
                                    arcpy.GetParameterAsText(1),   # census blocks
                                    arcpy.GetParameterAsText(2),   # GTFS zip (or blank)
                                    arcpy.GetParameterAsText(3),   # analysis day
                                    arcpy.GetParameterAsText(4),   # output feature class
                                    arcpy.GetParameterAsText(5),   # walking distance
                                    arcpy.GetParameterAsText(6))   # city name
    if result is None:
        arcpy.AddError('The transit analysis did not finish; see the messages above.')
