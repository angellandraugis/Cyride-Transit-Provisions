# Transit Provisions: URP 4560 Final Project

Author: Angel Landrau

A transit version of the Park Provisions script. For each census block
in Ames, it measures how much of the block is within walking distance of a
CyRide bus stop. The bus stops are downloaded and read straight from CyRide's
GTFS feed (.zip).

## Data

Put these in a 'data' folder next to the code:

- 'City_Limit_Boundaries_for_the_State_of_Iowa.shp' (City limits)
- 'census_block_2020.shp' (2020 census blocks)
- 'gtfs.zip'

The data file is too large for GitHub. Heres the CyBox link:
https://iastate.box.com/s/fbvgzb9wtwaxjavczygemj9c5ulsexsk

## How to run

There is only one program, so there is no run order. Pick one of these
three ways; all of them run the same analysis code in `transit_provisions.py`.

1. Script: run `transit_provisions.py` from ArcGIS Pro (Python window,
   notebook or IDE). It uses the files in `data/` and needs no arguments,
   because all paths come from the script's own folder.
2. Script tool: in Catalog, open `Complex_Scripts.atbx` and run
   Transit Provisions. (It points to `transit_provisions_tool.py`.)
3. Python toolbox: open `TransitPyt.pyt` and run Transit Provisions.
   If you edit the code while Pro is open, right-click the toolbox and choose
   Refresh.

### Tool parameters 

The script tool and the Python toolbox take the same inputs, in this order:

1. City Boundaries: city limits layer (City_Limit_Boundaries_for_the_State_of_Iowa.shp)
2. Census Blocks: census blocks layer (census_block_2020.shp)
3. GTFS Zip File: CyRide GTFS.zip
4. Analysis Day: which day's bus schedule to use (used Wednesday as default)
5. Output Feature Class: where to save results
6. Walking Distances: buffer around each stop (400 meters)
7. City Name: which city to analyze (Ames)

The code works with both 2010 and 2020 data: it looks for the city name field
(`NAME10`, `CITY_NAME`, `NAME20` or `NAME`) and the block ID field
(`GEOID10`, `GEOID20` or `GEOID`), and reprojects layers when needed.


## Use of AI

I used Claude Code to help write and debug this project.
Below are the prompts I used, what came back, and how the work changed as I
tested it in ArcGIS Pro.

### Prompts I used

#### Initial prompt

> Hello, can you help me with a GIS [Automation] project? it involves coding with python, turning
> complex script into a script toolbox, and a python toolbox. converting the complex
> script from an open space analysis to a transit analysis. these are my files...
> Processing a zip file for complexity points, as well as creating a python class.

Files given: the CyRide GTFS feed (`gtfs.zip`) and the Iowa DOT
"Iowa Public Transit GTFS Data" ArcGIS item (`.pitemx`).

Result: a first version (not included here). It analyzed each bus stop
(trips, headways, service level) and buffered the stops. Claude didn't have the
lecture script yet, so this version didn't follow the course's open space analysis. I then shared the Park Provisions lecture script and gave the AI the project requirements, and Claude helped rebuild the code to follow the complex script and meet the project requirements.


#### Debugging in ArcGIS Pro

These are the errors I ran into in ArcGIS Pro and how I fixed them:

1. FileNotFoundError ... 'transit_provisions.py`. I had pasted the placeholder
   path from the instructions. Fixed by using my real folder path.

2. FileNotFoundError again. The browser had saved the download as
   transit_provisions (1).py. Claude suggested finding the file with
   glob.glob(...); I renamed it to `transit_provisions.py` (the script tool and
   toolbox import it by that exact name) and checked that I had the newest versions.

3. ERROR 000732: 'incorporated_cities_2010.shp does not exist or is not supported`.
   Checking with `os.listdir()` and `arcpy.Exists()` showed the shapefiles were in
   subfolders of `data`, and the city boundaries were missing their `.shx` file.
   I copied the `.shx` from the class data and moved all the files into `data` with `shutil.move()`.

4. Success: the GTFS feed downloaded from CyRide (384 KB), 359 stops had
   Wednesday service, and the analysis finished in 39.7 seconds.

5. Script tool output disappeared. The script tool ran, but the messages said
   "Results saved to memory\tool_output": I had typed only a name for the output,
   so it was saved in the `memory` workspace and deleted by the `finally` cleanup.
   Claude added a check in `run()`: a plain name, or one in `memory`, now becomes
   `data\<name>.shp` in the project folder. The next run saved
   `data\tool_output.shp` correctly (18.7 seconds).

6. Python toolbox showed a red "!" and "access denied". Windows had marked the
   downloaded `.pyt` as blocked ("This file came from another computer"), and
   unblocking it didn't help. With extensions hidden, I had first opened the wrong
   file (`TransitPyt.pyt.xml`, ArcGIS metadata). Fix: I made a new Python
   toolbox in Pro (Catalog › New › Python Toolbox), pasted in the code and saved.
   Pro created that file itself, so Windows didn't block it, and the toolbox loaded.

7. Updating to newer data. The course data is from 2010, and Ames has grown
   since then. I downloaded 2020 census blocks (`census_block_2020.shp`) and the
   State of Iowa city limits (`City_Limit_Boundaries_for_the_State_of_Iowa.shp`).
   A short script in the Python window listed each file's fields and coordinate
   system: the blocks use `GEOID20` instead of `GEOID10`, the city names are in
   `CITY_NAME` (in capitals, "AMES"), and the city limits are in Web Mercator,
   whose "meters" are stretched about 1.35 times in Iowa. Claude added
   `find_field()` to pick whichever field name the data has, `match_city_name()`
   so "Ames" matches "AMES", and a step that projects the city boundary to the
   census blocks' UTM zone 15N so the 400 m buffers are real meters. The script
   uses the newer files if they are in `data`, otherwise the 2010 files.
   **Result:** the script tool ran with the new files in 13.2 seconds. The messages
   confirmed `CITY_NAME` and `GEOID20` were used and the city limits were projected
   from Web Mercator to UTM zone 15N. 361 stops had Wednesday service (359 with the
   2010 boundaries, because the current city limits are larger).

8. Bus routes for the map. In ModelBuilder I made points from the GTFS
   `shapes.txt` table with XY Table To Point, but Points To Line stopped with
   `IndexError: list index out of range`, with and without a Sort Field. Claude
   checked the feed: the 24 route shapes had clean coordinates and were already in
   order, so the problem was inside that tool. Claude suggested the GTFS Shapes To
   Features tool instead, which reads `shapes.txt` directly. I replaced Points To
   Line with it in my model and it worked. I symbolized the routes with Unique
   Values on `route_short_name`, using CyRide's route colors.

### How I modified the response

Claude's code did not run on my computer right away, so I tested it in ArcGIS Pro and fixed the problems with my files and setup. I then decided to replace the 2010 census block data with the 2020 census block data and current Ames city limits. When the Points to Line tool failed for the bus routes, I made them in Model Builder with GTFS Shapes to Features tool instead. I then symbolized and made the maps for the final poster.

## Data sources

- CyRide GTFS feed: https://www.cyride.net/gtf/gtfs.zip
- City Limit Boundaries for the State of Iowa (State of Iowa, via ArcGIS Hub): https://hub.arcgis.com/datasets/3e67361c3edb4e028f20a92c2ee44a08_0
- 2020 census blocks for Iowa (U.S. Census Bureau, via Iowa Geospatial Data): https://iowageodata2.s3.us-east-2.amazonaws.com/boundaries/census_block_2020.zip
- 2010 census blocks and incorporated city boundaries (course data, used as a fallback)
- Basemap: Esri Light Gray Canvas
