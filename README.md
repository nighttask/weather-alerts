# Maldives Weather Alerts

A free weather alert app for the Maldives and Sri Lanka. It includes:

- forecast alert levels (White, Yellow, Orange, Red) for all 20 atolls and 8 Sri Lankan areas, cross-checked across three forecast models (ECMWF, GFS, ICON)
- the official India Meteorological Department (RSMC New Delhi) cyclone forecast track with an uncertainty cone, read from IMD's latest advisory every 30 minutes
- a storm tracker for nearby depressions and cyclones, with a live Meteosat satellite image (every 15 minutes), a 3-hour satellite loop, an animated forecast storm path, and an embedded Windy animated wind, rain, wave and pressure map
- a 48-hour sea travel outlook for common speedboat routes
- airport weather reports (METAR)
- installs on your phone like a normal app, and still opens offline with the last forecast

Forecast levels are computed automatically and are **not official warnings**. Always follow the Maldives Meteorological Service.

## Put it online (free, about 10 minutes)

1. Create a free account at github.com and sign in.
2. Click **+** (top right) → **New repository**. Name it `weather-alerts`, choose **Public**, and click **Create repository**.
3. On the new repository page, click **uploading an existing file**. Drag in **everything inside this folder**, including the hidden `.github` folder. On a Mac, press Cmd+Shift+. in Finder to show hidden folders. Then click **Commit changes**.
   - If the `.github` folder won't upload: click **Add file → Create new file**, type `.github/workflows/update-data.yml` as the name, paste in the contents of that file, and commit.
4. Go to **Settings → Pages**. Under **Build and deployment**, choose **Deploy from a branch**, select branch **main** and folder **/ (root)**, then click **Save**.
5. Go to **Settings → Actions → General**. Under **Workflow permissions**, choose **Read and write permissions** and click **Save**.
6. Go to the **Actions** tab, open **Update weather data**, and click **Run workflow** once. After that it runs every 30 minutes on its own.
7. After a minute or two, the app is live at `https://YOUR-USERNAME.github.io/weather-alerts/`.

## Install it on your phone

- **Android (Chrome):** open the link and tap **Install app** in the app, or use ⋮ → **Add to Home screen**.
- **iPhone (Safari):** open the link, tap **Share** → **Add to Home Screen**.

Notifications appear while the app is open or running in the background. For alerts when it's closed, use the hourly official-alert check, which sends a push notification through the Claude app.

## Data sources

- Forecasts and marine data: Open-Meteo (open-meteo.com), free for non-commercial use
- Airport reports: NOAA Aviation Weather Center (aviationweather.gov)
- Official cyclone events: GDACS (gdacs.org)
- Official cyclone advisories and forecast track: India Meteorological Department, RSMC New Delhi (mausam.imd.gov.in)
- Satellite images: EUMETSAT Meteosat Indian Ocean coverage (view.eumetsat.int)
- Animated map: Windy.com embed
