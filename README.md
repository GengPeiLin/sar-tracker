# SAR Tracker

SAR Tracker is a web dashboard for finding Sentinel-1 and NISAR radar (SAR) acquisitions over Taiwan. It shows where recent and historical acquisitions exist, links to the archives that hold them, and helps you find the right products to download.

**Open the dashboard:** https://gengpeilin.github.io/sar-tracker/

## What It Shows

- Sentinel-1 and NISAR acquisition footprints over Taiwan, from 2014 to today.
- Filters for satellite, orbit direction, track/frame, product type, coverage, and bandwidth.
- A detail panel for each footprint with its granules, metadata, and archive links.
- Download helpers for the products you select.
- A `database:` timestamp in the header, so you can record exactly which catalog snapshot you used.

SAR Tracker does **not** host any imagery. It lists metadata and links to products distributed by ASF DAAC and the Copernicus Data Space Ecosystem (CDSE). The catalog is refreshed several times a day.

## How To Use It

1. Open the [dashboard](https://gengpeilin.github.io/sar-tracker/).
2. Choose a date window, then narrow by satellite, orbit direction, track/frame, or product type.
3. Click a footprint on the map to see its granules and archive links.
4. Download the products from the linked archive.
5. If you will cite the result, note the `database:` timestamp shown in the header.

## Coverage And Limits

The catalog covers Taiwan only. It is meant for finding and screening data, not as a complete record of either mission.

- Sentinel-1 coverage comes from the tracks that cover Taiwan plus a geographic Copernicus search.
- Frames are kept only if their centre lies between `21.5°N` and `26.85°N`, which removes products that just clip the area.
- Some Sentinel-1 records appear in only one of Copernicus or ASF, depending on what each archive holds.
- **A missing frame here does not prove no acquisition took place.** Check ASF or Copernicus directly before claiming that.

Details on where each field comes from are in [docs/data-sources.md](docs/data-sources.md).

## Citing SAR Tracker

If SAR Tracker helped you find data for a paper, report, or presentation, cite both the tool and the data products you downloaded. The data citations carry the scientific weight; SAR Tracker only points to them.

> GengPeiLin (2026). *SAR Tracker: a dashboard of Taiwan SAR satellite acquisitions.* https://github.com/GengPeiLin/sar-tracker

```bibtex
@software{sar_tracker,
  author = {GengPeiLin},
  title  = {SAR Tracker: a dashboard of Taiwan SAR satellite acquisitions},
  year   = {2026},
  url    = {https://github.com/GengPeiLin/sar-tracker},
  note   = {Catalog stamp: YYYY-MM-DD HH:mm UTC+8; accessed: YYYY-MM-DD}
}
```

Record the catalog stamp, not just the access date. The catalog is rewritten several times a day, so the header value (for example `database: 2026-07-27 13:41 UTC+8`) is what identifies the data you saw.

## Citing The Data

Use the example that matches the product you actually downloaded, and fill in your own years, product type, and access date.

### Sentinel-1 (from Copernicus CDSE or ASF DAAC)

Naming the source is a **condition of the Sentinel data licence**, not a courtesy. Whichever archive you downloaded from, include:

> Contains modified Copernicus Sentinel data [years].

A reference-list entry might read:

> European Space Agency / European Union. Sentinel-1 Single Look Complex products, [years]. Retrieved from [the Copernicus Data Space Ecosystem / ASF DAAC], accessed YYYY-MM-DD. Contains modified Copernicus Sentinel data [years].

Sentinel-1 granules distributed through ASF have no ASF DOI, so do not cite one. Sources: [Sentinel Data Legal Notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice), [CDSE Terms and Conditions](https://dataspace.copernicus.eu/terms-and-conditions).

### NISAR (from ASF DAAC)

Cite the dataset DOI of the exact product and release tier you used. **Beta and provisional products have different DOIs**, and the tier cannot be read from the granule name, so use the tier badge shown in the detail panel.

For L1 RSLC, the two citations are:

> NASA/JPL/NISAR. (2026). *NISAR Beta Range Doppler Single Look Complex Product (Version 1)* [Dataset]. NASA Alaska Satellite Facility Distributed Active Archive Center. https://doi.org/10.5067/NIL1RSLC-B1 Date Accessed: YYYY-MM-DD

> NASA/JPL/NISAR. (2026). *NISAR Provisional Range Doppler Single Look Complex Product (Version 1)* [Dataset]. NASA Alaska Satellite Facility Distributed Active Archive Center. https://doi.org/10.5067/NIL1RSLC-P1 Date Accessed: YYYY-MM-DD

Other NISAR products in the catalog (GSLC, GCOV, GUNW) each have their own DOI. Copy it from the product's page in [ASF Vertex](https://search.asf.alaska.edu/) or the [NASA Earthdata catalog](https://www.earthdata.nasa.gov/data/catalog) rather than guessing it from the pattern above.

**Beta products are uncalibrated.** They were released for familiarisation, not science. If your work relies on beta granules, say so and state the tier.

NISAR follows NASA's [Data Use and Citation Guidance](https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-use-guidance). ASF asks that published work using its data be sent to `uso@asf.alaska.edu`.

### Mission references

For background on the missions (in addition to, not instead of, the dataset citations above):

- Sentinel-1: [Torres et al. (2012)](https://doi.org/10.1016/j.rse.2011.05.028)
- NISAR: [Kellogg et al. (2020)](https://doi.org/10.1109/AERO47225.2020.9172638) and the [NISAR Data User Guide](https://doi.org/10.5281/zenodo.20218145)

## License

MIT, for the code only. Satellite data follows the terms of the archive it comes from.
