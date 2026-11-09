/**
 * Dark raster basemap that does not require a tile API key.
 * CARTO Dark Matter started watermarking "API key required" in Sept 2026.
 */
import { TileLayer } from 'react-leaflet'

export function DarkBasemap() {
  return (
    <>
      <TileLayer
        attribution='Tiles &copy; Esri &mdash; Esri, HERE, Garmin, FAO, NOAA, USGS'
        url="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
      />
      <TileLayer
        url="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}"
      />
    </>
  )
}
