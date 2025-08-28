import urllib.request
import os
import glob
import shutil
from tile_convert import bbox_to_xyz, tile_edges
from osgeo import gdal
import concurrent.futures

temp_dir = os.path.join(os.path.dirname(__file__), 'temp')

def fetch_tile_concurrently(x, y, z, tile_source):
    url = tile_source.replace(
        "{x}", str(x)).replace(
        "{y}", str(y)).replace(
        "{z}", str(z))

    if not tile_source.startswith("http"):
        return url.replace("file:///", "")

    path = f'{temp_dir}/{x}_{y}_{z}.png'
    req = urllib.request.Request(
        url,
        data=None,
        headers={
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) tiles-to-tiff/1.0 (+https://github.com/jimutt/tiles-to-tiff)'
        }
    )
    g = urllib.request.urlopen(req)
    with open(path, 'b+w') as f:
        f.write(g.read())
    return (x, y, z, path)

def merge_tiles(input_pattern, output_path):
    vrt_path = temp_dir + "/tiles.vrt"
    gdal.BuildVRT(vrt_path, glob.glob(input_pattern))
    gdal.Translate(output_path, vrt_path)


def georeference_raster_tile(x, y, z, path, tms):
    bounds = tile_edges(x, y, z, tms)
    gdal.Translate(os.path.join(temp_dir, f'{temp_dir}/{x}_{y}_{z}.tif'),
                   path,
                   outputSRS='EPSG:4326',
                   outputBounds=bounds
                   )

def convert(tile_source, output_dir, bounding_box, zoom):
    lon_min, lat_min, lon_max, lat_max = bounding_box

    # Script start:

    # extact {y} from tile_source, if -y then tms is True
    parts = tile_source.split("/")
    tms = parts[-1].split(".")[0].strip('{}')

    if tms.startswith("-"):
        #print("The string starts with '-'")
        tile_source = tile_source.replace("-", "")
        tms = True
        #print(f"tile_source is {tile_source}")
    else:
        #print("The string does not start with '-'")
        tms = False

    #print(f"tms is {tms}")

    if not os.path.exists(temp_dir):
        os.makedirs(temp_dir)

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    x_min, x_max, y_min, y_max = bbox_to_xyz(
        lon_min, lon_max, lat_min, lat_max, zoom, tms)


    total_tiles = (x_max - x_min + 1) * (y_max - y_min + 1)
    print(f"Fetching & georeferencing {total_tiles} tiles")

    # User confirmation
    user_input = input("Do you want to proceed? (yes/no): ")
    if user_input.lower() != 'yes':
        print("Operation cancelled by the user.")
        return

    current_tile = 1
    with concurrent.futures.ThreadPoolExecutor() as executor:
        futures = []
        for x in range(x_min, x_max + 1):
            for y in range(y_min, y_max + 1):
                futures.append(executor.submit(fetch_tile_concurrently, x, y, zoom, tile_source))

        for future in concurrent.futures.as_completed(futures):
                try:
                    x, y, zoom, png_path = future.result()
                    print(f"Fetching tile {current_tile}/{total_tiles} ({x},{y})...", end='\r')
                    georeference_raster_tile(x, y, zoom, png_path, tms)
                except Exception as e:
                    print(f"Error, failed to get {x},{y}: {e}")
                    pass
                current_tile += 1

    print("Resolving and georeferencing of raster tiles complete")

    print("Merging tiles")
    merge_tiles(temp_dir + '/*.tif', output_dir + '/merged.tif')
    print("Merge complete")

    shutil.rmtree(temp_dir)
