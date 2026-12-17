
"""
transit_provisions.py
Author: Angel Landrau
Email:  alandrau@iastate.edu
Date:   12/9/2026
URP 4560 Final Project

Overview:

Analyzes how well each census block in a city (Ames, Iowa) can reach public
transit (CyRide buses) on foot. This is a transit version of the Park
Provisions lecture script (by Brian Gelder): bus stops take the place of
parks and public lands..

Developed with help from Claude (AI).
"""

import csv
import io
import os
import time
import urllib.request
import zipfile
from collections import defaultdict
from os.path import join as opj

import arcpy
import matplotlib
matplotlib.use('Agg')  c
import matplotlib.pyplot as plt


# Web service for the CyRide GTFS feed (external content we download)
GTFS_URL = 'https://www.cyride.net/gtf/gtfs.zip'
# A GTFS feed is a .zip of comma-separated .txt tables; these are the ones we need
REQUIRED_GTFS_FILES = ['stops.txt', 'routes.txt', 'trips.txt', 'stop_times.txt']
DAYS_OF_WEEK = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
WGS84 = 4326   # GTFS stop coordinates are always WGS 1984 latitude/longitude

# Set to True by the script tool and Python toolbox so messages go to the
# Geoprocessing pane; a standalone run prints them instead.
RUNNING_AS_TOOL = False




def msg(text, level='message'):
    """Print a message (standalone script) or add it to the tool messages."""
    if RUNNING_AS_TOOL:
        if level == 'error':
            arcpy.AddError(text)
        elif level == 'warning':
            arcpy.AddWarning(text)
        else:
            arcpy.AddMessage(text)
    else:
        print(level.upper() + ': ' + text if level != 'message' else text)


def get_home_folder():
    """Return the folder this script is in, so the project folder can be moved
    anywhere. Falls back to the current working folder (e.g. in a notebook)."""
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


def download_gtfs(url, out_zip, backup_zip=None):
    """Download a GTFS feed from the web to out_zip and return its path.
    If the download fails, return backup_zip instead (if there is one)."""
    msg('Downloading GTFS feed from ' + url)
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        with open(out_zip, 'wb') as zip_file:
            zip_file.write(data)
        if not zipfile.is_zipfile(out_zip):
            raise ValueError('the download is not a zip file')
        msg('Downloaded ' + str(round(len(data) / 1024)) + ' KB to ' + out_zip)
        return out_zip
    except (OSError, ValueError) as error:
        if backup_zip and os.path.isfile(backup_zip):
            msg('Download failed (' + str(error) + '); using ' + backup_zip, 'warning')
            return backup_zip
        raise ValueError('Could not download ' + url + ' and no backup copy was found')


def output_folder(output_fc):
    """Folder for the extra files (downloaded zip, GTFS tables, chart). If the
    output is inside a geodatabase, use the folder that holds the .gdb, because
    ordinary files must not be put inside a geodatabase folder."""
    folder = os.path.dirname(os.path.abspath(output_fc))
    if folder.lower().endswith('.gdb'):
        folder = os.path.dirname(folder)
    return folder


# Field names, so the code works with 2010 and 2020 data.
CITY_NAME_FIELDS = ['NAME10', 'CITY_NAME', 'NAME20', 'NAME']
BLOCK_ID_FIELDS = ['GEOID10', 'GEOID20', 'GEOID']


def match_city_name(city_boundaries, name_field, cityName):
    """Return the city name exactly as it is written in the data, so 'Ames'
    also finds 'AMES'. Raises ValueError if the city is not in the data."""
    with arcpy.da.SearchCursor(city_boundaries, [name_field]) as scur:
        for row in scur:
            if row[0] and row[0].strip().upper() == cityName.strip().upper():
                return row[0]
    raise ValueError('No city named ' + cityName + ' in the ' + name_field + ' field')


def find_field(dataset, candidates):
    """Return the first field name in candidates that the dataset has.
    Lets the tool use 2010 census data (GEOID10, NAME10) or 2020 census
    data (GEOID20, NAME) without changing the code."""
    field_names = [fld.name.upper() for fld in arcpy.ListFields(dataset)]
    for name in candidates:
        if name.upper() in field_names:
            return name
    raise ValueError('None of these fields were found in ' + str(dataset) + ': ' +
                     ', '.join(candidates))


def check_gtfs_zip(zip_path):
    """Return an error message if zip_path is not a usable GTFS feed, else None.
    Used by the Python toolbox to validate its GTFS parameter."""
    if not zipfile.is_zipfile(zip_path):
        return 'This file is not a valid .zip file.'
    with zipfile.ZipFile(zip_path) as zip_file:
        tables = [os.path.basename(name).lower() for name in zip_file.namelist()]
    missing = [table for table in REQUIRED_GTFS_FILES if table not in tables]
    if missing:
        return 'Not a GTFS feed. Missing: ' + ', '.join(missing)
    return None



class GTFSFeed:
    """A GTFS transit feed, read directly from its .zip file.

    Use it in a 'with' block so the zip file is always closed:
        with GTFSFeed(r'data\\gtfs.zip') as feed:
            print(feed)
            stops_fc = feed.to_feature_class('memory', 'gtfs_stops', spatial_ref, 'Wednesday')
    """

    def __init__(self, zip_path):
        # Make sure the file is really a zip file before opening it
        if not zipfile.is_zipfile(zip_path):
            raise ValueError(str(zip_path) + ' is not a valid .zip file')
        self.zip_path = zip_path
        self.zip = zipfile.ZipFile(zip_path)

        # Map each table name to its path inside the zip, e.g. 'stops.txt' -> 'gtfs/stops.txt'
        # (some feeds are zipped inside a folder; skip Mac '__MACOSX' clutter)
        self.tables = {}
        for name in self.zip.namelist():
            base = os.path.basename(name).lower()
            if base.endswith('.txt') and '__MACOSX' not in name:
                self.tables[base] = name

        # Make sure every table we need is in the zip
        missing = [table for table in REQUIRED_GTFS_FILES if table not in self.tables]
        if missing:
            self.zip.close()
            raise ValueError('The GTFS zip file is missing: ' + ', '.join(missing))

        # Load the small tables into dictionaries keyed by their ID
        self.stops = {row['stop_id']: row for row in self.read_table('stops.txt')}
        self.routes = {row['route_id']: row for row in self.read_table('routes.txt')}
        self.trips = {row['trip_id']: row for row in self.read_table('trips.txt')}

    # these two methods let the class be used in a 'with' block
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def close(self):
        self.zip.close()

    def __str__(self):
        agency = 'GTFS feed'
        if 'agency.txt' in self.tables:
            agency = next(self.read_table('agency.txt'))['agency_name']
        return (agency + ': ' + str(len(self.routes)) + ' routes, ' + str(len(self.stops))
                + ' stops, ' + str(len(self.trips)) + ' trips')

    def read_table(self, table):
        """Yield each row of a GTFS table as a dictionary, read straight from the zip."""
        with self.zip.open(self.tables[table]) as raw:
            text = io.TextIOWrapper(raw, encoding='utf-8-sig')   # bytes -> text
            for row in csv.DictReader(text):                     # text -> dictionaries
                yield {key.strip(): (value or '').strip() for key, value in row.items() if key}

    def extract(self, folder):
        """Unzip every GTFS table into a folder and return the folder."""
        os.makedirs(folder, exist_ok=True)
        for base, name in self.tables.items():
            with open(opj(folder, base), 'wb') as out_file:
                out_file.write(self.zip.read(name))
        return folder

    def route_name(self, route_id):
        """Public name of a route: its number (short name) if it has one."""
        route = self.routes.get(route_id, {})
        return route.get('route_short_name') or route.get('route_long_name') or route_id

    def active_service_ids(self, day):
        """Service IDs (schedules) that run on a day of the week, from calendar.txt."""
        if 'calendar.txt' not in self.tables:
            # no weekly calendar in this feed - count every trip
            return {trip['service_id'] for trip in self.trips.values()}
        return {row['service_id'] for row in self.read_table('calendar.txt')
                if row.get(day.lower()) == '1'}

    def day_trip_ids(self, day):
        """IDs of the trips that run on a day of the week."""
        service = self.active_service_ids(day)
        return {trip_id for trip_id, trip in self.trips.items() if trip['service_id'] in service}

    def trips_per_stop(self, day):
        """Count the bus trips at each stop on a day of the week, and list the routes.
        Returns {stop_id: (number_of_trips, [route names])}."""
        day_trips = self.day_trip_ids(day)
        stop_trips = defaultdict(set)    # stop_id -> trip_ids that stop there
        stop_routes = defaultdict(set)   # stop_id -> route names
        for row in self.read_table('stop_times.txt'):
            trip_id = row['trip_id']
            if trip_id in day_trips:
                stop_trips[row['stop_id']].add(trip_id)
                stop_routes[row['stop_id']].add(self.route_name(self.trips[trip_id]['route_id']))

        # sort route names so '2' comes before '11'
        return {stop_id: (len(stop_trips[stop_id]),
                          sorted(stop_routes[stop_id], key=lambda name: (len(name), name)))
                for stop_id in self.stops}

    def trips_per_route(self, day):
        """Number of trips each route makes on a day of the week: {route name: trips}."""
        counts = defaultdict(int)
        for trip_id in self.day_trip_ids(day):
            counts[self.route_name(self.trips[trip_id]['route_id'])] += 1
        return dict(counts)

    def to_feature_class(self, workspace, name, spatial_ref, day):
        """Write the bus stops to a point feature class in spatial_ref, with the number
        of trips on 'day' (DAY_TRIPS) and the routes that serve each stop (ROUTES)."""
        counts = self.trips_per_stop(day)

        stops_fc = arcpy.CreateFeatureclass_management(workspace, name, 'POINT',
                                                       spatial_reference=spatial_ref)
        field_specs = [['STOP_ID', 'TEXT', 20], ['STOP_NAME', 'TEXT', 100],
                       ['DAY_TRIPS', 'LONG', None], ['ROUTES', 'TEXT', 100]]
        field_names = []
        for field_name, field_type, length in field_specs:
            added = arcpy.AddField_management(stops_fc, field_name, field_type, field_length=length)
            field_names.append(added.getInput(1))     # list method: append

        # GTFS is in WGS 1984 lat/long; project each point to the census data's system
        wgs84 = arcpy.SpatialReference(WGS84)
        transforms = arcpy.ListTransformations(wgs84, spatial_ref)
        transform = transforms[0] if transforms else None

        skipped = []
        with arcpy.da.InsertCursor(stops_fc, ['SHAPE@'] + field_names) as icur:
            for stop_id, stop in self.stops.items():
                # skip stations/entrances (location_type 1+); keep the boarding stops
                if stop.get('location_type', '') not in ('', '0'):
                    skipped.append(stop_id)
                    continue
                point = arcpy.PointGeometry(arcpy.Point(float(stop['stop_lon']),
                                                        float(stop['stop_lat'])), wgs84)
                if transform:
                    point = point.projectAs(spatial_ref, transform)
                else:
                    point = point.projectAs(spatial_ref)
                trips, routes = counts[stop_id]
                icur.insertRow([point, stop_id, stop.get('stop_name', '')[:100],
                                trips, ', '.join(routes)[:100]])
        if skipped:
            msg('Skipped ' + str(len(skipped)) + ' stations/entrances that are not bus stops')
        return stops_fc





def transit_provisions(city_boundaries, state_census, gtfs_zip, analysis_day,
                       output_fc, buff_dist, cityName):
    """Analyze census blocks in a city for walking access to bus stops.
    Returns the output feature class."""
    buff_value = buff_dist.split()[0]

   
    arcpy.env.scratchWorkspace = 'memory'
    arcpy.env.workspace = 'memory'
    arcpy.env.overwriteOutput = True
    msg('scratch is ' + str(arcpy.env.scratchWorkspace))

    # Works with 2010 data (NAME10, GEOID10) or 2020 data (CITY_NAME or NAME, GEOID20)
    nameField = find_field(city_boundaries, CITY_NAME_FIELDS)
    geoidField = find_field(state_census, BLOCK_ID_FIELDS)
    msg('Using city name field ' + nameField + ' and block ID field ' + geoidField)
    cityName = match_city_name(city_boundaries, nameField, cityName)

   
    msg('Selecting city')
    cityBoundary = arcpy.Select_analysis(city_boundaries,
                                         where_clause=nameField + ' = \'' + cityName + '\'')

    msg('Clipping census blocks')
    cityCensusBlocks = arcpy.Clip_analysis(state_census, cityBoundary)

    # Areas and distances must be in meters. Census Bureau (TIGER) downloads are in
    # latitude/longitude, so project them to UTM zone 15N (meters) when needed.
    census_sr = arcpy.Describe(state_census).spatialReference
    if census_sr.type == 'Geographic':
        census_sr = arcpy.SpatialReference(26915)
        msg('Census data is in latitude/longitude; projecting to ' + census_sr.name)
        cityCensusBlocks = arcpy.Project_management(cityCensusBlocks, 'memory\\blocksProj',
                                                    census_sr)
    # The city must be in the same meters as the blocks (e.g. not Web Mercator,
    # whose 'meters' are stretched about 1.35 times in Iowa)
    city_sr = arcpy.Describe(cityBoundary).spatialReference
    if city_sr.name != census_sr.name:
        msg('Projecting city boundary from ' + city_sr.name + ' to ' + census_sr.name)
        cityBoundary = arcpy.Project_management(cityBoundary, 'memory\\cityProj', census_sr)

    # 'Buffering the city so stops just outside the limits still count
    msg('Buffering city')
    cityBoundaryBuffer = arcpy.Buffer_analysis(cityBoundary, buffer_distance_or_field=buff_dist)

    
    msg('Reading GTFS zip file')
    with GTFSFeed(gtfs_zip) as feed:
        msg(str(feed))
        tables_folder = feed.extract(opj(output_folder(output_fc), 'gtfs_tables'))
        msg('Extracted GTFS tables to ' + tables_folder)
        msg('Creating bus stops with trips on ' + analysis_day)
        allStops = feed.to_feature_class('memory', 'gtfs_stops', census_sr, analysis_day)

    msg('Clipping bus stops to those near city')
    cityStops = arcpy.Clip_analysis(allStops, cityBoundaryBuffer)

    msg('Selecting stops with service on ' + analysis_day)
    servedStops = arcpy.Select_analysis(cityStops, where_clause='DAY_TRIPS > 0')
    stopCount = arcpy.GetCount_management(servedStops)
    msg('Stops with service: ' + str(stopCount[0]))

    # 'Buffer each stop by walking distance
    msg('Buffering bus stops')
    stopBuffer = arcpy.Buffer_analysis(servedStops, buffer_distance_or_field=buff_dist)

    cityIntersectBuffer = arcpy.Intersect_analysis([cityCensusBlocks, stopBuffer])

    # Add result fields to census blocks
    # Block Access = area within 400 m of stop
    addAccess = arcpy.AddField_management(cityCensusBlocks, 'BLK_ACCESS', 'DOUBLE', 10, 3)
    # Access_Fraction = walkable area divided by block area
    addFrac = arcpy.AddField_management(cityCensusBlocks, 'ACC_FRAC', 'DOUBLE', 10, 3)
    # Trip Access: like ACC_FRAC, but each stop's buffer counts once per bus trip,
    # so a block near a busy stop scores higher than a block near a quiet one
    addTrips = arcpy.AddField_management(cityCensusBlocks, 'TRIP_ACC', 'DOUBLE', 10, 3)

    msg('Census blocks: ' + str([fld.name for fld in arcpy.ListFields(cityCensusBlocks)]))

    # Blocks can overlap several stop buffers, add area for each block ID.
    # One pass through the intersect into dictionaries (faster than a cursor per block)
    msg('Starting calculations')
    blockAccess = defaultdict(float)
    blockTripAccess = defaultdict(float)
    with arcpy.da.SearchCursor(cityIntersectBuffer, [geoidField, 'SHAPE@AREA', 'DAY_TRIPS']) as scur:
        for geoid, area, trips in scur:
            blockAccess[geoid] += area
            blockTripAccess[geoid] += area * (trips or 0)

    with arcpy.da.UpdateCursor(cityCensusBlocks, [geoidField, addAccess.getInput(1), addFrac.getInput(1),
                                                  addTrips.getInput(1), 'SHAPE@']) as ucur:
        for urow in ucur:
            cumArea = blockAccess.get(urow[0], 0.0)
            # Block area within 400 meters of stops
            urow[1] = cumArea
            # divide by the block's full area tp get ACC_FRAC and TRIP_ACC, from SHAPE@
            block_area = urow[4].area
            if block_area > 0:
                urow[2] = cumArea / block_area
                urow[3] = blockTripAccess.get(urow[0], 0.0) / block_area
            else:
                urow[2] = 0.0
                urow[3] = 0.0
           
            ucur.updateRow(urow)
    msg('Finished calculations')

    msg('Calculating distance from blocks to bus stops')
    gnt = arcpy.GenerateNearTable_analysis(cityCensusBlocks, servedStops, closest='ALL',
                                           search_radius=buff_dist)

    addInv = arcpy.AddField_management(gnt, 'INV_DIST', 'DOUBLE')
    calcInv = arcpy.CalculateField_management(gnt, addInv.getInput(1),
                                              str(buff_value) + ' - !NEAR_DIST!', 'PYTHON3')

    msg('Running statistics on second method')
    stats = arcpy.Statistics_analysis(calcInv, statistics_fields=[[addInv.getInput(1), 'SUM']],
                                      case_field='IN_FID')

    descCensus = arcpy.Describe(cityCensusBlocks)
    sumField = stats.getInput(1).split()[1] + '_' + addInv.getInput(1)
    joined = arcpy.JoinField_management(cityCensusBlocks, descCensus.OIDFieldName, stats,
                                        'IN_FID', [sumField])

    msg('Copying results')
    
    copied = arcpy.CopyFeatures_management(joined, output_fc)
    return copied[0]


def make_charts(output_fc, gtfs_zip, analysis_day, chart_png):
    """Save a two-panel matplotlib figure for the poster and return its path:
    left, how much of each census block is within walking distance of a stop;
    right, how many bus trips each route makes on the analysis day."""
    access = []
    with arcpy.da.SearchCursor(output_fc, ['ACC_FRAC']) as scur:
        for row in scur:
            access.append(row[0] or 0.0)
    no_access = len([value for value in access if value == 0])

    with GTFSFeed(gtfs_zip) as feed:
        route_trips = feed.trips_per_route(analysis_day)
    routes = sorted(route_trips, key=lambda name: (len(name), name))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    ax1.hist(access, bins=20, color='#2b6cb0', edgecolor='white')
    ax1.set_title('Census blocks by walking access to a bus stop')
    ax1.set_xlabel('ACC_FRAC (buffer area / block area; >1 = overlapping stops)')
    ax1.set_ylabel('Number of census blocks')
    ax1.text(0.97, 0.95, str(no_access) + ' of ' + str(len(access)) + ' blocks\nhave no stop nearby',
             transform=ax1.transAxes, ha='right', va='top')

    ax2.bar(routes, [route_trips[name] for name in routes], color='#c53030')
    ax2.set_title('CyRide trips per route on ' + analysis_day)
    ax2.set_xlabel('Route')
    ax2.set_ylabel('Trips')

    fig.tight_layout()
    fig.savefig(chart_png, dpi=200)
    plt.close(fig)
    return chart_png


def run(city_boundaries, state_census, gtfs_source, analysis_day, output_fc, buff_dist, cityName):
    """Run the whole project: get the GTFS feed, analyze, chart.
    gtfs_source is a .zip path, a web address, or empty (download from CyRide).
    Returns the output feature class, or None if something failed."""
    start = time.perf_counter()
    # A plain name like 'tool_output' would be saved in the memory workspace and
    # deleted at the end, so put it in the project's data folder as a shapefile
    if not os.path.isabs(output_fc) or output_fc.lower().startswith('memory'):
        output_fc = opj(get_home_folder(), 'data', os.path.basename(output_fc))
        if not output_fc.lower().endswith('.shp'):
            output_fc = output_fc + '.shp'
        msg('Output will be saved as ' + output_fc)
    out_folder = output_folder(output_fc)
    backup_zip = opj(get_home_folder(), 'data', 'gtfs.zip')
    try:
        # Get the GTFS feed: download it, or use the zip file given
        if not gtfs_source:
            gtfs_zip = download_gtfs(GTFS_URL, opj(out_folder, 'gtfs_download.zip'), backup_zip)
        elif gtfs_source.lower().startswith('http'):
            gtfs_zip = download_gtfs(gtfs_source, opj(out_folder, 'gtfs_download.zip'), backup_zip)
        else:
            gtfs_zip = gtfs_source

        result = transit_provisions(city_boundaries, state_census, gtfs_zip, analysis_day,
                                    output_fc, buff_dist, cityName)
        chart = make_charts(result, gtfs_zip, analysis_day, opj(out_folder, 'transit_charts.png'))
        msg('Results saved to ' + str(result))
        msg('Chart saved to ' + chart)
        return result
    except ValueError as error:          # problems with the GTFS feed
        msg('GTFS ERROR: ' + str(error), 'error')
    except arcpy.ExecuteError:           # a geoprocessing tool failed
        msg('ArcPy ERRORS:\n' + arcpy.GetMessages(2), 'error')
    finally:
        # always clean up the memory workspace and report the run time
        cleared = arcpy.Delete_management('memory')
        end = time.perf_counter()
        msg(f'Execution took: {end - start:.1f} seconds')
    return None


if __name__ == '__main__':
    # set up inputs
    home = get_home_folder()
    data_folder = opj(home, 'data')
    # use the newer files (State of Iowa city limits, 2020 census blocks) if they
    # are in the data folder, otherwise the 2010 course data
    city_boundaries = opj(data_folder, 'City_Limit_Boundaries_for_the_State_of_Iowa.shp')
    state_census = opj(data_folder, 'census_block_2020.shp')
    if os.path.exists(city_boundaries) and os.path.exists(state_census):
        msg('Using current city limits and 2020 census blocks')
    else:
        city_boundaries = opj(data_folder, 'incorporated_cities_2010.shp')
        state_census = opj(data_folder, 'census_2010_blocks.shp')
        msg('2020 files not found in data folder; using 2010 census data')

    gtfs_source = GTFS_URL
    analysis_day = 'Wednesday'
    output_fc = opj(data_folder, 'transit_analysis_output.shp')
    buff_dist = '400 METERS'
    cityName = 'Ames'

    run(city_boundaries, state_census, gtfs_source, analysis_day, output_fc, buff_dist, cityName)
