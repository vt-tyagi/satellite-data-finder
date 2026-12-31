"""
Web page for the satellite data finder: choose a point or an area on the world map and the dates, get the list of satellite files.

  streamlit run web_page.py          (or double-click start_web_page.bat)

The search itself is in satellite_data_finder.py, the satellites are in satellite_list.py.
"""
import base64
import json
import re

import altair as alt
import folium
import pandas as pd
import streamlit as st
from folium.plugins import Draw
from streamlit_folium import st_folium

import satellite_data_finder as finder
from satellite_list import catalogues, satellites

# ---------------- settings ----------------
made_by = "[Vaibhav Tyagi](https://vt-tyagi.github.io/)"          # name and link at the bottom of every page
github_repository = "vt-tyagi/satellite-data-finder"              # for example "my-name/satellite-data-finder": the Issues and Feedback pages link to it
max_days = 366                      # longest period for one search
max_days_geostationary = 31         # these need one question per day and satellite
max_radius_km = 1000
map_height = 430
map_background = "Esri WorldPhysical"          # a map without borders: many others draw the border of India wrongly
background_zoom = 8                            # this map has no more detail
india_file = finder.here / "india_outline.json"      # made by make_india_outline.py
group_names = {"rain": ":material/rainy: Rain", "cloud": ":material/cloud: Clouds", "wind": ":material/air: Sea wind",
               "imager": ":material/photo_camera: Images", "sar": ":material/radar: Radar images (SAR)", "geostationary": ":material/public: Weather satellites"}
group_help = {"rain": "rain radars and microwave sensors", "cloud": "cloud radars and lidars, they see a thin line below the satellite", "wind": "wind over the sea",
              "imager": "pictures of clouds, land and sea", "sar": "radar pictures of the ground, day and night, through clouds", "geostationary": "a picture of the same area every 10 to 30 minutes"}
covers_colour, part_colour, near_colour = "#257de0", "#f47230", "#666666"
ways = [":material/draw: Draw on the map", ":material/location_on: Type a point", ":material/crop_free: Type a box", ":material/flag: All of India"]

st.set_page_config(page_title="Satellite data finder", page_icon=":material/satellite_alt:", layout="wide")
today = pd.Timestamp.now("UTC").date()


def banner(title, text):
    # the page removes drawings written directly in html, so the satellite is a picture inside the address
    drawing = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 160">
        <circle cx="215" cy="150" r="78" fill="#4fa3ff" opacity="0.35"/>
        <ellipse cx="215" cy="110" rx="135" ry="42" fill="none" stroke="white" stroke-width="1.4" stroke-dasharray="5 5" transform="rotate(-22 215 110)"/>
        <g transform="translate(150 78) rotate(-22)"><rect x="-6" y="-6" width="12" height="12" rx="2" fill="white"/>
          <rect x="-26" y="-4" width="17" height="8" fill="#9fd0ff"/><rect x="9" y="-4" width="17" height="8" fill="#9fd0ff"/></g></svg>"""
    picture = base64.b64encode(drawing.encode()).decode()
    st.html(f"""
    <div style="background: linear-gradient(110deg, #071a38 0%, #0f3d7a 60%, #257de0 100%); border-radius: 18px; padding: 30px 34px; color: white; position: relative; overflow: hidden;">
      <img src="data:image/svg+xml;base64,{picture}" alt="" style="position: absolute; right: 0; top: 0; height: 100%; opacity: 0.6;">
      <div style="position: relative; max-width: 640px;">
        <div style="font-size: 2rem; font-weight: 700; line-height: 1.2;">{title}</div>
        <div style="font-size: 1.05rem; margin-top: 8px; opacity: 0.92;">{text}</div>
      </div>
    </div>""")


def use_example():
    """Fills in a search that always gives results and starts it."""
    st.session_state.update(way=ways[2], west=76.0, east=80.0, south=8.0, north=13.0, first_day=pd.Timestamp("2026-07-01").date(),
                            last_day=pd.Timestamp("2026-07-07").date(), groups=["rain", "cloud", "wind", "sar"], only=[], start_search=True)


# ---------------- page: find data ----------------
def choose_place():
    """The map and the inputs for the place. Returns the point or the area, its name, and what is wrong with it."""
    lat = lon = area = place = problem = None
    way = st.segmented_control("Where?", ways, default=ways[0], key="way", persist_state="session", required=True, label_visibility="collapsed")

    india = json.loads(india_file.read_text())
    world = folium.Map(location=[15, 20], zoom_start=2, min_zoom=2, tiles=None)
    folium.TileLayer(map_background, max_native_zoom=background_zoom, max_zoom=14).add_to(world)
    folium.PolyLine([[(y, x) for x, y in outline] for outline in india], color="black", weight=1.2, interactive=False).add_to(world)

    if way == ways[0]:
        st.caption("Press a button on the left side of the map (polygon, rectangle or point), then draw. Click the first corner again to finish a polygon. The last shape is used.")
        style = {"shapeOptions": {"color": covers_colour}}
        Draw(show_geometry_on_click=False, draw_options=dict(polyline=False, circle=False, circlemarker=False, marker=True, polygon=style, rectangle=style)).add_to(world)
        drawn = st_folium(world, height=map_height, use_container_width=True, returned_objects=["all_drawings"], key="map_to_draw").get("all_drawings")
        if drawn:
            shape = drawn[-1]["geometry"]
            if shape["type"] == "Point":
                lon, lat = shape["coordinates"][:2]
                lon = (lon + 180) % 360 - 180            # the world map repeats itself
            else:
                corners = shape["coordinates"][0]
                try:
                    area = finder.make_area([c[0] for c in corners], [c[1] for c in corners])
                    place = f"Area around {area['lat']:.2f}, {area['lon']:.2f}"
                except ValueError as error:
                    problem = f"Please draw another shape: {error}."
    elif way == ways[1]:
        left, right = st.columns(2)
        lat = left.number_input("Latitude (north is positive)", -90.0, 90.0, 0.0, format="%.4f", key="lat", persist_state="session")
        lon = right.number_input("Longitude (east is positive)", -180.0, 180.0, 0.0, format="%.4f", key="lon", persist_state="session")
        folium.CircleMarker([lat, lon], radius=8, color=covers_colour, fill=True, fill_opacity=0.6).add_to(world)
        st_folium(world, height=map_height, use_container_width=True, returned_objects=[], key=f"point_{lat}_{lon}", center=[lat, lon], zoom=3)
    elif way == ways[2]:
        for name, value in dict(west=70.0, east=80.0, south=5.0, north=15.0).items():
            st.session_state.setdefault(name, value)
        boxes = st.columns(4)
        west = boxes[0].number_input("West longitude", -180.0, 180.0, format="%.3f", key="west", persist_state="session")
        east = boxes[1].number_input("East longitude", -180.0, 180.0, format="%.3f", key="east", persist_state="session", help="Smaller than west: the box crosses the date line.")
        south = boxes[2].number_input("South latitude", -90.0, 90.0, format="%.3f", key="south", persist_state="session")
        north = boxes[3].number_input("North latitude", -90.0, 90.0, format="%.3f", key="north", persist_state="session")
        try:
            area = finder.make_box(west, south, east, north)
            place = f"Box {west:g} to {east:g} E, {south:g} to {north:g} N"
            folium.Rectangle([[south, west], [north, east + 360 if east < west else east]], color=covers_colour, fill=True, fill_opacity=0.15).add_to(world)
        except ValueError as error:
            problem = f"Please change the bounds: {error}."
        st_folium(world, height=map_height, use_container_width=True, returned_objects=[], key=f"box_{west}_{east}_{south}_{north}", center=[area["lat"], area["lon"]] if area else None, zoom=3)
    else:
        area, place = finder.make_area(outlines=india), "India"
        folium.Polygon([[[(y, x) for x, y in outline]] for outline in india], color=covers_colour, weight=1.5, fill=True, fill_opacity=0.2, interactive=False).add_to(world)
        st_folium(world, height=map_height, use_container_width=True, returned_objects=[], key="india", center=[22, 82], zoom=4)

    if area:
        lat, lon = area["lat"], area["lon"]
        st.success(f"{place}, about {area['polygon'].area:,.0f} km²", icon=":material/check_circle:")
    elif lat is not None:
        place = f"Point {lat:.4f}, {lon:.4f}"
        st.success(place, icon=":material/check_circle:")
    if problem:
        st.error(problem)
    return lat, lon, area, place


def run_search(lat, lon, area, place, first_day, last_day, radius, chosen):
    """Checks the inputs, asks the catalogues and keeps the result."""
    days = (last_day - first_day).days + 1
    message = None
    if place is None:
        message = "Please choose a place first: draw a point, a rectangle or a polygon on the map, or type it."
    elif not chosen:
        message = "Please choose at least one kind of data."
    elif days < 1:
        message = "The last day is before the first day."
    elif days > max_days:
        message = f"Please search at most {max_days} days at once."
    elif days > max_days_geostationary and any(satellites[key]["group"] == "geostationary" for key in chosen):
        message = f"Please search at most {max_days_geostationary} days at once for weather satellites, or leave them out."
    if message:
        st.session_state.pop("result", None)         # an old list below the message would confuse
        st.error(message)
        return

    start, end = pd.Timestamp(first_day), pd.Timestamp(last_day) + pd.Timedelta(days=1)
    passes, scans, summary = [], [], []
    bar = st.progress(0.0, "Asking the satellite catalogues ... Please wait, a click stops the search.")
    st.session_state.searching = True
    for key, (text, rows, files) in finder.check_satellites(chosen, lon, lat, start, end, radius, area):
        passes += rows
        scans += files
        geostationary = satellites[key]["group"] == "geostationary"
        counts = {"Files": len(rows) + len(files), "Cover it": len(files) if geostationary else sum(row["covers_site"] == "yes" for row in rows)}
        if area:
            counts["Cover part of it"] = sum(row["covers_site"] == "partly" for row in rows)
            if geostationary and "part of the area" in text:
                counts["Cover it"], counts["Cover part of it"] = 0, len(files)
        if text.startswith("NOT CHECKED"):
            counts = dict.fromkeys(counts)               # not known, so not 0
        remark = satellites[key].get("note", "") if rows else "" if text.startswith("0 files") else text
        summary.append({"Satellite": satellites[key]["name"]} | counts | {"Remark": remark, "key": key})
        bar.progress(len(summary) / len(chosen), f"{satellites[key]['name']} is ready ({len(summary)} of {len(chosen)}). Please wait, a click stops the search.")
    bar.empty()
    # keep the result: Streamlit runs this script again after every click
    st.session_state.searching = False
    st.session_state.number = st.session_state.get("number", 0) + 1
    st.session_state.result = dict(number=st.session_state.number, kinds=list(dict.fromkeys(satellites[key]["group"] for key in chosen)), place=place, is_area=bool(area), first_day=first_day, last_day=last_day, radius=radius, start=start, end=end,
                                   passes=pd.DataFrame(passes), scans=pd.DataFrame(scans), summary=pd.DataFrame(summary).astype({name: "Int64" for name in summary[0] if name not in ("Satellite", "Remark", "key")}))


def time_plot(table, r):
    """One mark per file and pass. Returns the row that was clicked, or None."""
    # what covers_site means: words, colour and marker, in drawing order (the last one is on top)
    looks = {"no": ("close to it", near_colour, "cross"), "unknown": ("data gap, may cover it", near_colour, "diamond"),
             "partly": ("covers part of it", part_colour, "triangle-up"), "yes": ("covers it", covers_colour, "circle")}
    plotted = table.dropna(subset=["time_utc"])
    if plotted.empty:
        return None
    looks = {k: v for k, v in looks.items() if k in set(plotted.covers_site)}
    plotted = plotted.assign(data=[looks[c][0] for c in plotted.covers_site], layer=[list(looks).index(c) for c in plotted.covers_site], row=plotted.index).sort_values("layer")
    # without the time zone the browser would take the times as local time and shift the marks
    plotted = plotted.assign(time_text=plotted.time_utc.dt.strftime("%Y-%m-%d %H:%M:%S"), time_utc=plotted.time_utc.dt.tz_localize("UTC"))
    words, colours, markers = (list(x) for x in zip(*looks.values()))
    order = [s["name"] for s in satellites.values() if s["name"] in set(plotted.satellite)]
    details = ["covered_percent"] if "covered_percent" in plotted else []
    pick = alt.selection_point(name="pick", fields=["row"], empty=False)
    chart = alt.Chart(plotted[["time_utc", "time_text", "satellite", "data", "distance_to_data_km", "row"] + details]).mark_point(filled=True, opacity=1, cursor="pointer").encode(
        x=alt.X("time_utc:T", title="time (UTC)", scale=alt.Scale(type="utc", domain=[r["start"].isoformat() + "Z", r["end"].isoformat() + "Z"])),
        y=alt.Y("satellite:N", title=None, sort=order, axis=alt.Axis(labelLimit=250)),
        color=alt.Color("data:N", title=None, scale=alt.Scale(domain=words, range=colours), legend=alt.Legend(orient="top", direction="vertical")),
        shape=alt.Shape("data:N", title=None, scale=alt.Scale(domain=words, range=markers)),
        size=alt.condition(pick, alt.value(260), alt.value(75)),
        tooltip=[alt.Tooltip("satellite:N", title="satellite"), alt.Tooltip("time_text:N", title="time (UTC)"), alt.Tooltip("data:N", title="data")]
                + ([alt.Tooltip("covered_percent:Q", title="covered part (%)")] if details else [alt.Tooltip("distance_to_data_km:Q", title="distance to data (km)")]),
    ).properties(height=alt.Step(28)).configure_axis(grid=False).add_params(pick)
    event = st.altair_chart(chart, width="stretch", on_select="rerun", selection_mode="pick", key=f"time_plot_{r['number']}")          # a new search starts without a clicked mark
    clicked = event.selection.get("pick", [])
    return int(clicked[0]["row"]) if clicked and "row" in clicked[0] and clicked[0]["row"] in table.index else None


def show_pass(row):
    """Card with everything about one pass."""
    source = next(c for c in catalogues.values() if c["name"] == row.source)
    with st.container(border=True):
        left, right = st.columns([3, 1], vertical_alignment="center")
        left.markdown(f"**{row.satellite}** on {row.time_utc:%Y-%m-%d} at {row.time_utc:%H:%M:%S} UTC")
        left.code(row.file, language=None)
        if row.note:
            left.caption(row.note)
        if row.link:
            right.link_button("Get file", row.link, type="primary", icon=":material/download:", width="stretch")
        else:
            right.link_button(f"Open {row.source}", source["page"], icon=":material/open_in_new:", width="stretch")
        left.caption(source["how"])


def show_result():
    r = st.session_state.result
    passes, scans, summary = r["passes"], r["scans"], r["summary"]
    label = re.sub(r"[^\w.-]+", "_", f"{r['place']}_{r['first_day']}_{r['last_day']}")
    st.header(r["place"], anchor=False)
    st.caption(f"{r['first_day']} to {r['last_day']}, " + ("only data inside the area" if r["is_area"] else f"within {r['radius']} km") + ". Searched: " + ", ".join(group_names[k].split(": ", 1)[1] for k in r["kinds"]))

    failed = summary[summary.Remark.str.startswith("NOT CHECKED")]
    if len(failed):
        st.error(f"NOT CHECKED, the catalogue did not answer: {', '.join(failed.Satellite)}. Data may exist, please search again.")

    numbers = st.columns(4)
    numbers[0].metric("Satellites with data", int((summary.Files > 0).sum()), border=True)
    numbers[1].metric("Files of passes", len(passes), border=True)
    numbers[2].metric("Cover the whole area" if r["is_area"] else "Cover the point", int((passes.covers_site == "yes").sum()) if len(passes) else 0, border=True)
    numbers[3].metric("Weather satellite scans", len(scans), border=True)
    if not len(passes) and not len(scans) and not len(failed):
        st.info("No files were found. The tab **By satellite** shows the reason for some satellites. Try other dates or more kinds of data. New files can take days or weeks to appear.")

    # say it here: otherwise people think that the search missed these satellites
    outside_keys = summary.key[summary.Remark.str.startswith("outside its period")]
    later = [f"{satellites[key]['name']} (from {satellites[key]['first']})" for key in outside_keys if pd.Timestamp(satellites[key]["first"]) >= r["end"]]
    ended = [f"{satellites[key]['name']} (until {satellites[key]['last']})" for key in outside_keys if pd.Timestamp(satellites[key]["first"]) < r["end"]]
    if later:
        st.info("**Not started yet on these dates:** " + ", ".join(later), icon=":material/schedule:")
    if ended:
        st.caption("Already ended before these dates: " + ", ".join(ended))

    timeline, files, by_satellite = st.tabs([":material/timeline: Timeline", ":material/table_rows: List of files", ":material/satellite_alt: By satellite"])
    table = pd.DataFrame()
    if len(passes):
        passes = passes.sort_values(["time_utc", "file_start"]).reset_index(drop=True)
        table = passes.assign(satellite=[satellites[key]["name"] for key in passes.satellite])
    with timeline:
        if len(table):
            st.write("**Click a mark** to see its file. Marks can lie on top of each other, **List of files** shows them all.")
            clicked = time_plot(table, r)
            if clicked is not None:
                show_pass(table.loc[clicked])
            no_time = table.time_utc.isna().sum()
            if no_time:
                st.caption(f"Not in the plot: {no_time} file(s) whose pass time could not be calculated. They are at the end of the list.")
        elif len(scans):
            st.write("Weather satellites always see the same area, so there are no single passes. Get their files in **List of files**.")
        else:
            st.write("Nothing to show.")

    with files:
        if len(table):
            first, second = st.columns([2, 1], vertical_alignment="bottom")
            names = list(dict.fromkeys(table.satellite))
            wanted = first.multiselect("Show only", names, placeholder="all satellites", key=f"wanted_{r['number']}")
            shown = table[table.satellite.isin(wanted)] if wanted else table
            if second.checkbox("Only passes that cover " + ("the whole area" if r["is_area"] else "the point"), key=f"covering_{r['number']}"):
                shown = shown[shown.covers_site == "yes"]
            columns = ["time_utc", "satellite", "covers_site"] + (["covered_percent"] * ("covered_percent" in table) if r["is_area"] else ["distance_to_data_km"]) + ["link", "source", "file", "track_distance_km", "direction", "note"]
            st.dataframe(shown[columns].assign(link=shown.link.replace("", None)), hide_index=True, width="stretch", height=420, column_config={
                "time_utc": st.column_config.DatetimeColumn("time (UTC)", format="YYYY-MM-DD HH:mm:ss"),
                "covers_site": "covers it",
                "covered_percent": st.column_config.NumberColumn("covered part (%)", format="%.0f"),
                "distance_to_data_km": st.column_config.NumberColumn("distance to data (km)", format="%.1f"),
                "track_distance_km": st.column_config.NumberColumn("distance to swath middle (km)", format="%.1f"),
                "link": st.column_config.LinkColumn("download", display_text="get file")})
            st.download_button(f"Save these {len(shown)} passes (csv)", passes.loc[shown.index].to_csv(index=False), f"{label}_passes.csv", "text/csv", icon=":material/save:")
        if len(scans):
            scans = scans.sort_values(["time_utc", "satellite"])
            st.write("**Weather satellites:** one row per scan.")
            st.dataframe(scans.assign(satellite=[satellites[key]["name"] for key in scans.satellite], link=scans.link.replace("", None)), hide_index=True, width="stretch", height=250, column_config={
                "time_utc": st.column_config.DatetimeColumn("time (UTC)", format="YYYY-MM-DD HH:mm:ss"),
                "link": st.column_config.LinkColumn("download", display_text="get file")})
            st.download_button(f"Save these {len(scans)} scans (csv)", scans.to_csv(index=False), f"{label}_geostationary.csv", "text/csv", icon=":material/save:")
        used = [c for c in catalogues.values() if c["name"] in set(table.get("source", [])) | set(scans.get("source", []))]
        if used:
            with st.expander("How do I get these files?", icon=":material/help:"):
                for c in used:
                    st.markdown(f"**{c['name']}:** {c['how']} [Open {c['name']}]({c['page']})" + (f" · [Free account]({c['account']})" if c["account"] else ""))

    with by_satellite:
        outside = summary.Remark.str.startswith("outside its period")
        if (~outside).any():
            st.dataframe(summary[~outside].drop(columns="key"), hide_index=True, width="stretch", height="content")
        if outside.any():
            with st.expander(f"{outside.sum()} satellites have no data in this period"):
                st.dataframe(summary.loc[outside, ["Satellite", "Remark"]], hide_index=True, width="stretch", height="content")


def find_data():
    banner("Which satellites saw your place?", "Choose a place and dates, get the list of the files.")
    left, right = st.columns([2, 1], gap="medium")
    with left:
        st.subheader("1. Where?", anchor=False)
        lat, lon, area, place = choose_place()
    with right:
        st.subheader("2. When?", anchor=False)
        st.session_state.setdefault("first_day", today - pd.Timedelta(days=14))
        st.session_state.setdefault("last_day", today - pd.Timedelta(days=7))
        first_day = st.date_input("First day", min_value=pd.Timestamp("1997-12-07"), max_value=today, key="first_day", persist_state="session")
        last_day = st.date_input("Last day", min_value=pd.Timestamp("1997-12-07"), max_value=today, key="last_day", persist_state="session")
        st.subheader("3. What?", anchor=False)
        st.session_state.setdefault("groups", ["rain", "cloud", "wind", "sar"])
        groups = st.pills("Kind of data", list(group_names), selection_mode="multi", format_func=group_names.get, key="groups", persist_state="session", label_visibility="collapsed", wrap=True)
        radius = 0             # for an area: only passes with data inside it
        with st.expander("More choices"):
            names = {key: s["name"] for key, s in satellites.items() if s["group"] in groups}
            only = st.multiselect("Only these satellites", list(names), format_func=names.get, placeholder="all of the kinds above", key="only", persist_state="session")
            if lat is not None and not area:
                radius = st.number_input("Distance from the point (km)", 0, max_radius_km, finder.default_radius_km, step=50, key="radius", persist_state="session", help="A pass is listed if its data come this close to the point. 0: only passes over the point.")
        search = st.button("Search", type="primary", icon=":material/search:", width="stretch")
        st.button("Show me an example", on_click=use_example, icon=":material/lightbulb:", width="stretch")

    start_search = st.session_state.pop("start_search", False)
    if st.session_state.pop("searching", False) and not (search or start_search):
        st.warning("The last search was stopped by a click. Press **Search** to start it again.")
    if search or start_search:
        run_search(lat, lon, area, place, first_day, last_day, radius, only or list(names))
    if "result" in st.session_state:
        st.divider()
        show_result()


# ---------------- page: satellites ----------------
def show_satellites():
    banner("The satellites", "What each one measures, and from when to when its files exist.")
    groups = st.pills("Kind of data", list(group_names), selection_mode="multi", format_func=group_names.get, label_visibility="collapsed", wrap=True)
    for group in groups or group_names:
        st.subheader(group_names[group], anchor=False)
        st.caption(group_help[group])
        st.dataframe(pd.DataFrame([{"Satellite": s["name"], "First day": s["first"], "Last day": s.get("last", "still running"), "Files from": catalogues[s["catalogue"]]["name"], "Remark": s.get("note", "")}
                                   for s in satellites.values() if s["group"] == group]), hide_index=True, width="stretch", height="content")


# ---------------- page: quick guide ----------------
def quick_guide():
    banner("Quick guide", "From a place on the map to the files, in one minute.")
    steps = [(":material/location_on: 1. Choose a place", "Draw a point, a rectangle or a polygon on the map. Or type a point or a box, or take all of India."),
             (":material/calendar_month: 2. Choose the dates", f"Up to {max_days} days in one search, or {max_days_geostationary} days with weather satellites."),
             (":material/satellite_alt: 3. Choose the data", "Rain, clouds, sea wind, images, radar images or weather satellites. Then press **Search**."),
             (":material/download: 4. Get the files", "Click a mark in the timeline, or open **List of files**. You can save the list as csv.")]
    for column, (title, text) in zip(st.columns(4), steps):
        with column.container(border=True, height="stretch"):
            st.markdown(f"**{title}**")
            st.write(text)
    st.subheader("What do the marks mean?", anchor=False)
    st.markdown("""
| Mark | Meaning |
|---|---|
| :blue[●] covers it | the data cover the point or the whole area |
| :orange[▲] covers part of it | the data cover a part of the area, the list shows how many percent |
| ✚ close to it | only for a point: the data come close, but do not reach it |
| ◆ data gap | the satellite passed, but some data are missing there |
""")
    st.page_link(page_find, label="Start a search", icon=":material/search:")


# ---------------- page: help ----------------
def show_help():
    banner("Help", "Short answers to common questions.")
    questions = {
        "How do I get the files?": "\n".join(f"- **{c['name']}:** {c['how']} [Open {c['name']}]({c['page']})" + (f" · [Free account]({c['account']})" if c["account"] else "") for c in catalogues.values()),
        "Why is there no download link for some files?": "ESA, Copernicus, EUMETSAT and MOSDAC do not allow direct links from other web pages. We show the file name instead of a link that does not work.",
        "I found 0 files. Does that mean there are no data?": "For older dates, yes: the catalogue has no file there. For the last days or weeks the files may not be in the catalogue yet.",
        "What does NOT CHECKED mean?": "The catalogue did not answer. Data may exist. Please search again after a few minutes.",
        "Can I see future passes?": "No. Every row is a file that exists.",
        "How exact are the times?": "GPM radar and EarthCARE: about 1 second. ASCAT: a few seconds. AMSR2, GMI and TMI: up to 2 minutes. MODIS, VIIRS and Sentinel-3: the middle of a file of some minutes. All times are UTC.",
        "Does \"covers it\" promise good data?": "No. The satellite looked there, but clouds, land, rain or quality flags can still leave gaps in the data.",
        "How large can my area be?": f"It may reach {finder.max_area_reach_km} km from its centre. Sentinel-2 is searched only up to {finder.max_tile_area_reach_km} km, because it has very many small tiles.",
        "Which satellites are missing?": "RISAT and EOS-04 (their catalogue needs a login), Oceansat-3 (no positions in the catalogue), ERS, JERS and RADARSAT-1. Ask for others on the **Issues** page.",
        "Which boundary of India is used?": "The outline follows Survey of India records, from [this shapefile](https://github.com/AnujTiwari/India-State-and-Country-Shapefile-Updated-Jan-2020) by Anuj Tiwari.",
        "Who made this, and who provides the data?": f"This website is developed and maintained by **{made_by}**. Made for education and to make it easier to find satellite data for research.\n\nThe data belong to the agencies that make and share them. Thanks to NASA, JAXA, ESA, the European Union's Copernicus programme, "
            "ISRO (MOSDAC), NOAA, JMA and EUMETSAT for their open catalogues, to Anuj Tiwari for the India shapefile, and to Esri for the background map. "
            "This website is not an official service of these agencies. If you use the data in your work, please cite the agency that provides them.",
        "Disclaimer": "\n".join([
            "- **No guarantee:** the website is free and comes as it is. Times, positions and coverage are calculated and can be wrong, and files can be missing. Please check the original file before you use it.",
            "- **Not for safety decisions:** do not use it for weather warnings, navigation, emergencies or other decisions where an error could cause harm.",
            "- **Data rules:** each agency has its own rules for using and citing its data. Please follow them.",
            "- **Map boundaries:** the outlines on the map are only for choosing an area. They are not a legal or official statement about any border.",
            "- **Other websites:** the download links lead to websites that we do not control.",
            "- **Privacy:** this website asks for no name or account and does not save your searches. The place and dates are sent to the data catalogues to find the files. The hosting company may keep its own visitor records.",
        ]),
    }
    for question, answer in questions.items():
        with st.expander(question):
            st.markdown(answer)


# ---------------- pages: issues and feedback, both on GitHub ----------------
def github_card(column, title, text, button, address):
    with column.container(border=True, height="stretch"):
        st.markdown(f"**{title}**")
        st.write(text)
        st.link_button(button, f"https://github.com/{github_repository}/{address}", type="primary", width="stretch", disabled=not github_repository)


def show_issues():
    banner("Issues", "Something is wrong, or a satellite is missing? Tell us.")
    left, middle, right = st.columns(3)
    github_card(left, ":material/bug_report: Report a problem", "A wrong time, a broken link, an error message.", "Report a problem", "issues/new?template=report_problem.yml")
    github_card(middle, ":material/add_circle: Ask for a satellite", "A satellite, a sensor or a kind of data that you need.", "Ask for a satellite", "issues/new?template=request_satellite.yml")
    github_card(right, ":material/list: See all issues", "Look if somebody already reported it, and what was done.", "See all issues", "issues")
    st.caption("You need a free GitHub account." if github_repository else "These buttons work as soon as the page is on GitHub.")


def show_feedback():
    banner("Feedback", "What do you like? What could be easier? How do you use it?")
    left, right = st.columns(2)
    github_card(left, ":material/forum: Join the discussion", "Ask questions, share ideas, and show what you did with the data.", "Open the discussions", "discussions")
    github_card(right, ":material/star: Do you like it?", "Give the project a star on GitHub, so that others find it too.", "Open the project", "")
    st.caption("You need a free GitHub account to write." if github_repository else "These buttons work as soon as the page is on GitHub.")


page_find = st.Page(find_data, title="Find data", icon=":material/search:", default=True)
st.navigation([page_find,
               st.Page(show_satellites, title="Satellites", icon=":material/satellite_alt:", url_path="satellites"),
               st.Page(quick_guide, title="Quick guide", icon=":material/menu_book:", url_path="guide"),
               st.Page(show_help, title="Help", icon=":material/help:", url_path="help"),
               st.Page(show_issues, title="Issues", icon=":material/bug_report:", url_path="issues"),
               st.Page(show_feedback, title="Feedback", icon=":material/forum:", url_path="feedback")], position="top").run()

st.divider()
st.caption(f"Developed and maintained by **{made_by}**. Made for education and to make it easier to find satellite data for research.  \nMany thanks to the data providers: NASA, JAXA, ESA, Copernicus, ISRO, NOAA, JMA and EUMETSAT. This is not an official service of these agencies.  \nNo guarantee that the results are complete or correct. Not for safety decisions. See **Disclaimer** on the Help page.", text_alignment="center")
