# exp: the fish as a geodatabase

Seed, 2026-09-28. Status: idea. Build the private version first; generalize here later.

**The idea.** A fish's crystals map onto a GIS schema with no invention needed:

| Fish | GIS |
|---|---|
| crystal | feature |
| crystal text | Text field |
| timestamp | Date field |
| vector | BLOB field |
| formation | feature dataset |
| the 8 cognitive dimensions | attribute domain (only valid codes) |
| links between crystals | relationship class, keyed on a GlobalID |

Free GIS formats make this an easy add for anyone who wants it. For the open version, target
**GeoPackage (.gpkg)**, an open standard that QGIS and most other tools read. The Esri file geodatabase is
proprietary.

**Why.** It gives a fish a way to see its own shape — a map of itself — and gives people a tool they
may already know (QGIS, ArcGIS) to explore it.

**Order.** 1) private build and use; 2) decide whether the vector goes in as a BLOB or stays in the JSONL
(it is most of the bytes); 3) an `export --gpkg` verb here.
