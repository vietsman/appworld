#!/usr/bin/env python3
"""Generate the AppWorld Revival static store from catalog.json.

Output (default ./_site) is a plain static tree served by GitHub Pages:
  catalog.json                     machine catalog for the client
  ClientAPI/usfpage/*.xml          store home + per-segment pages
  ClientAPI/contentpage/<id>.xml   app detail pages
  ClientAPI/categorypage/<id>.xml  category listings
  ClientAPI/vendorpage/<id>.xml    vendor listings
  ClientAPI/availablestores.xml    store availability
  storeconfig.xml                  ClientAPI-style client settings
  images/icons/<id>.png            generated icon placeholders
  images/screenshots/<id>-N.png    generated screenshot placeholders
  index.html                       human landing page

Usage: python3 tools/generate.py [--out _site] [--check]
"""

import argparse
import json
import math
import os
import shutil
import struct
import sys
import zlib
from xml.sax.saxutils import escape, quoteattr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ICON_SIZE = 144
SHOT_W, SHOT_H = 720, 1280

# Distinct placeholder palettes, picked by app index.
PALETTES = [
    ((0x1B, 0x5E, 0x20), (0xA5, 0xD6, 0xA7)),
    ((0x0D, 0x47, 0xA1), (0x90, 0xCA, 0xF9)),
    ((0x4A, 0x14, 0x8C), (0xCE, 0x93, 0xD8)),
    ((0x8C, 0x2A, 0x0A), (0xFF, 0xAB, 0x91)),
    ((0x00, 0x4D, 0x40), (0x80, 0xCB, 0xC4)),
    ((0x33, 0x33, 0x1A), (0xFF, 0xF5, 0x9D)),
    ((0x1A, 0x23, 0x7E), (0x9F, 0xA8, 0xDA)),
    ((0x5B, 0x2A, 0x00), (0xFF, 0xCC, 0x80)),
    ((0x37, 0x00, 0x47), (0xE0, 0xB0, 0xFF)),
    ((0x00, 0x29, 0x3B), (0x84, 0xFF, 0xFF)),
    ((0x15, 0x15, 0x15), (0xCF, 0xCF, 0xCF)),
    ((0x62, 0x00, 0x20), (0xFF, 0x80, 0x9B)),
]


def png_bytes(width, height, rows):
    """rows: list of bytearray, each width*3 RGB bytes."""
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def write_png(path, width, height, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png_bytes(width, height, rows))


def blend(a, b, t):
    return int(a + (b - a) * t)


def icon_rows(index):
    bg, fg = PALETTES[index % len(PALETTES)]
    rows = []
    cx = cy = ICON_SIZE / 2.0
    radius = ICON_SIZE * 0.34
    for y in range(ICON_SIZE):
        row = bytearray()
        for x in range(ICON_SIZE):
            # rounded-square background
            edge = 12
            inside = (edge <= x < ICON_SIZE - edge and edge <= y < ICON_SIZE - edge)
            if not inside:
                row += bytes(bg)
                continue
            # diagonal sheen
            t = ((x + y) % ICON_SIZE) / float(ICON_SIZE)
            r = blend(bg[0], fg[0], 0.25 + 0.5 * t)
            g = blend(bg[1], fg[1], 0.25 + 0.5 * t)
            b = blend(bg[2], fg[2], 0.25 + 0.5 * t)
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy)
            kind = index % 4
            if kind == 0 and d < radius:  # disc
                r, g, b = 255, 255, 255
            elif kind == 1 and abs(dx) < radius * 0.5 and abs(dy) < radius:  # bar
                r, g, b = 255, 255, 255
            elif kind == 2 and abs(dx) + abs(dy) < radius * 1.3:  # diamond
                r, g, b = 255, 255, 255
            elif kind == 3 and (x // 18 + y // 18) % 2 == 0 and d < radius * 1.2:  # checker
                r, g, b = 255, 255, 255
            row += bytes((r, g, b))
        rows.append(row)
    return rows


def screenshot_rows(index, shot):
    bg, fg = PALETTES[index % len(PALETTES)]
    rows = []
    header = 180 + 40 * shot
    for y in range(SHOT_H):
        t = y / float(SHOT_H)
        base = (blend(bg[0], 255, 0.15 + 0.2 * t),
                blend(bg[1], 255, 0.15 + 0.2 * t),
                blend(bg[2], 255, 0.15 + 0.2 * t))
        row = bytearray()
        for x in range(SHOT_W):
            r, g, b = base
            if header <= y < header + 90:  # title bar
                r, g, b = fg
            elif 300 + 60 * shot <= y < 300 + 60 * shot + 260 and 60 <= x < SHOT_W - 60:
                r, g, b = 255, 255, 255  # card
            elif 620 + 40 * shot <= y < 660 + 40 * shot and 100 <= x < SHOT_W - 100:
                r, g, b = fg  # text line
            elif 700 + 40 * shot <= y < 730 + 40 * shot and 100 <= x < SHOT_W - 300:
                r, g, b = fg
            row += bytes((r, g, b))
        rows.append(row)
    return rows


def xml_doc(body):
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n"


def app_by_id(catalog, app_id):
    for app in catalog["apps"]:
        if app["id"] == app_id:
            return app
    raise KeyError(app_id)


def vendor_name(catalog, vendor_id):
    for vendor in catalog["vendors"]:
        if vendor["id"] == vendor_id:
            return vendor["name"]
    return vendor_id


def category_title(catalog, category_id):
    for cat in catalog["categories"]:
        if cat["id"] == category_id:
            return cat["title"]
    return category_id


def content_ref(app):
    return ('<content id=%s type=%s name=%s vendor=%s icon=%s price=%s rating="%s"/>'
            % (quoteattr(app["id"]), quoteattr("media" if app["productType"] in (5, 6) else "app"),
               quoteattr(app["name"]), quoteattr(app["vendor"] if "vendor" in app else ""),
               quoteattr("images/icons/%s.png" % app["id"]), quoteattr(app["price"]),
               app["rating"]))


# --- storefront page vocabulary (reverse engineered from libAppWorldStoreFront) ---
# <page> is the response root.  A type-9 panel (placed last) builds the segment
# bar from its <link> children: linktype 9 is a tab named by tabgroup.  Body
# panels carry groupby=<tabgroup>; every panel whose groupby matches a tab is
# inserted into that tab's GroupDataModel (sub_113B34 -> insertList).  A row
# link's listdisplaytype selects the row QML (content-stack-item, music-track,
# 4-col-grid-icon, promotion-banner, page-header, ...).

def link_tab(segment):
    return ('<link id=%s linktype="9" displaystyle="20" tabgroup=%s displayname=%s name=%s/>'
            % (quoteattr("tab_" + segment["id"]), quoteattr(segment["id"]),
               quoteattr(segment["title"]), quoteattr(segment["id"])))


def link_tab_dropdown(segment):
    # type-25 panels render a DropDown; its options use the link subtitle as
    # the option text and the last link's displayname as the control title.
    return ('<link id=%s linktype="9" displaystyle="20" tabgroup=%s displayname=%s '
            'subtitle=%s name=%s/>'
            % (quoteattr("dd_" + segment["id"]), quoteattr(segment["id"]),
               quoteattr(segment["title"]), quoteattr(segment["title"]),
               quoteattr(segment["id"])))


def link_app(catalog, segment, app):
    kind = "music-track" if app["productType"] == 5 else "content-stack-item"
    # displaystyle selects the carousel card class in sub_1787F0:
    # 2 = AppCarouselCard, 3 = MusicCarouselCard, 4 = VideoCarouselCard,
    # 20 = ListCarouselCard.  Any other value produces a null card.
    card = {5: 3, 6: 4}.get(app["productType"], 2)
    # listdisplaytype is parsed as an integer by the stock client; 6 selects
    # the content-row path in the row-type selector (sub_10AFDC).
    return ('<link id=%s linktype="3" displaystyle="%d" listdisplaytype="6" name=%s displayname=%s subtitle=%s '
            'url=%s icon=%s ratinglevel="%d" producttype="%d"/>'
            % (quoteattr(app["id"]), card,
               quoteattr(app["id"]), quoteattr(app["name"]),
               quoteattr(vendor_name(catalog, app["vendorId"])),
               quoteattr(catalog["store"]["baseUrl"].rstrip("/") + "/ClientAPI/contentpage/%s/" % app["id"]),
               quoteattr("images/icons/%s.png" % app["id"]),
               int(float(app["rating"])), app["productType"]))


def render_usfpage(catalog, segment):
    body = ['<page id=%s pagetype="usfpage" name=%s usepagination="false">'
            % (quoteattr(segment["id"]), quoteattr(segment["title"]))]
    featured = [a for a in catalog["apps"]][:4]
    if featured:
        body.append('  <panel id="featured" type="1" displayname="Featured" groupby=%s maxrows="1" maxcolumns="1">'
                    % quoteattr(segment["id"]))
        for app in featured:
            seg = next(s for s in catalog["segments"] if s["productType"] == app["productType"])
            body.append("    " + link_app(catalog, seg, app))
        body.append("  </panel>")
    body.append('  <panel id="tabs-actions" type="7" displayname="Tabs">')
    for seg in catalog["segments"]:
        body.append('    <link id=%s name=%s displayname=%s subtitle=%s linktype="0" displaystyle="20" url=%s/>'
                    % (quoteattr("tab_" + seg["id"]), quoteattr(seg["id"]),
                       quoteattr(seg["title"]), quoteattr(seg["title"]),
                       quoteattr(catalog["store"]["baseUrl"].rstrip("/") + "/ClientAPI/usfpage/")))
    body.append("  </panel>")
    body.append('  <panel id="tabs-dropdown" type="25" displayname="Tabs">')
    for seg in catalog["segments"]:
        body.append("    " + link_tab_dropdown(seg))
    body.append("  </panel>")
    for seg in catalog["segments"]:
        body.append('  <panel id=%s groupby=%s maxrows="100" maxcolumns="1">'
                    % (quoteattr("content_" + seg["id"]), quoteattr(seg["id"])))
        for app in catalog["apps"]:
            if app["productType"] == seg["productType"]:
                body.append("    " + link_app(catalog, seg, app))
        body.append("  </panel>")
    body.append('  <panel id="content_categories" groupby="apps" maxrows="100" maxcolumns="1">')
    for cat in catalog["categories"]:
        body.append('    <link id=%s displaystyle="20" listdisplaytype="6" name=%s displayname=%s subtitle="Category" url=%s ratinglevel="0" producttype="%d"/>'
                    % (quoteattr("cat_" + cat["id"]), quoteattr(cat["id"]),
                       quoteattr(cat["title"]),
                       quoteattr(catalog["store"]["baseUrl"].rstrip("/") + "/ClientAPI/categorypage/%s.xml" % cat["id"]),
                       cat["productType"]))
    body.append("  </panel>")
    body.append('  <panel id="tabs" type="9" displayname="Tabs">')
    for seg in catalog["segments"]:
        body.append("    " + link_tab(seg))
    body.append('    <link id="tab_categories" linktype="9" displaystyle="20" tabgroup="categories" displayname="Categories" name="categories"/>')
    body.append("  </panel>")
    body.append("</page>")
    return xml_doc("\n".join(body))


def render_availablestores(catalog):
    body = ['<page id="stores" pagetype="availablestores" name=%s displayname=%s>'
            % (quoteattr(catalog["store"]["name"]), quoteattr(catalog["store"]["name"]))]
    body.append('  <panel id="stores" type="0" displayname="Stores" maxrows="10" maxcolumns="1">')
    # The link name becomes a PPS attribute name in
    # /pps/system/appworld/available_stores, so it must not contain spaces
    # (a space makes the client's PPS write fail with EINVAL).
    body.append('    <link id="default" name="url" displaystyle="20" displayname=%s url=%s/>'
                % (quoteattr(catalog["store"]["name"]),
                   quoteattr(catalog["store"]["baseUrl"].rstrip("/") + "/ClientAPI/usfpage/")))
    body.append("  </panel>")
    body.append("</page>")
    return xml_doc("\n".join(body))


def render_mypreloadeditems(catalog):
    return render_locker_page("preloaded", "mypreloadeditems", "Preloaded", catalog)


def render_myitems(catalog):
    return render_locker_page("myitems", "myitems", "My Apps", catalog)


def render_empty_locker(page_id, pagetype, title):
    return xml_doc('<locker id=%s pagetype=%s name=%s displayname=%s>\n</locker>'
                   % (quoteattr(page_id), quoteattr(pagetype),
                      quoteattr(title), quoteattr(title)))


def render_purchasehistory(catalog):
    return render_locker_page("history", "mypurchasehistory", "Purchase History", catalog)


def render_subscriptions(catalog):
    return render_locker_page("subs", "mysubscriptions", "Subscriptions", catalog)


def render_locker_page(page_id, pagetype, title, catalog):
    # Locker-style pages are parsed by sub_AFA30, which requires a <locker>
    # root; its <content> children are appended to the page's link list.
    app = catalog["apps"][0]
    body = ['<locker id=%s pagetype=%s name=%s displayname=%s>'
            % (quoteattr(page_id), quoteattr(pagetype), quoteattr(title), quoteattr(title))]
    body.append('  <content id=%s type="app" rating="%s" purchaseid="1001" '
                'refunded="false" createddate="20260101000000" '
                'forsaledate="20260101000000">'
                % (quoteattr(app["id"]), app["rating"]))
    body.append('    <name>%s</name>' % escape(app["name"]))
    body.append('    <shortdescription>%s</shortdescription>' % escape(app["shortDescription"]))
    body.append('    <description>%s</description>' % escape(app["description"]))
    body.append('    <vendor><id>%s</id><name>%s</name></vendor>'
                % (escape(app["vendorId"]), escape(vendor_name(catalog, app["vendorId"]))))
    body.append("  </content>")
    body.append("</locker>")
    return xml_doc("\n".join(body))


def release_ms(date_str):
    import datetime
    d = datetime.datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
    return int(d.timestamp() * 1000)


def render_contentpage(catalog, app):
    vendor = vendor_name(catalog, app["vendorId"])
    cat_title = category_title(catalog, app["category"])
    base = catalog["store"]["baseUrl"].rstrip("/")
    body = ['<page id=%s pagetype="contentpage" name=%s>'
            % (quoteattr(app["id"]), quoteattr(app["name"]))]
    body.append('  <panel id="detail" type="13" displayname=%s maxrows="1" maxcolumns="1">'
                % quoteattr(app["name"]))
    body.append('    <link id=%s linktype="9" displaystyle="2" listdisplaytype="6" name=%s '
                'displayname=%s subtitle=%s url=%s icon=%s ratinglevel="%d" producttype="%d">'
                % (quoteattr(app["id"]), quoteattr(app["id"]),
                   quoteattr(app["name"]), quoteattr(vendor),
                   quoteattr(base + "/ClientAPI/contentpage/%s/" % app["id"]),
                   quoteattr(base + "/images/icons/%s.png" % app["id"]),
                   int(float(app["rating"])), app["productType"]))
    body.append('      <description>%s</description>' % escape(app["description"]))
    body.append('      <content id=%s rating="%s" reviewCount="%d">'
                % (quoteattr(app["id"]), app["rating"], app["reviewCount"]))
    body.append('        <name>%s</name>' % escape(app["name"]))
    body.append('        <shortdescription>%s</shortdescription>' % escape(app["shortDescription"]))
    body.append('        <description>%s</description>' % escape(app["description"]))
    body.append('        <vendor id=%s>%s</vendor>' % (quoteattr(app["vendorId"]), escape(vendor)))
    body.append('        <product type="%d" icon=%s name=%s contenttype="%d" ratingcode=%s/>'
                % (app["productType"], quoteattr(base + "/images/icons/%s.png" % app["id"]),
                   quoteattr(app["name"]), app["productType"], quoteattr(str(app["rating"]))))
    body.append('        <filebundle id=%s version=%s reldate="%d" size="%d" instsize="%d"/>'
                % (quoteattr(app["id"]), quoteattr(app["version"]),
                   release_ms(app["releaseDate"]), app["size"], app["size"]))
    body.append('        <categories>')
    body.append('          <category id=%s name=%s/>' % (quoteattr(app["category"]), quoteattr(cat_title)))
    body.append('        </categories>')
    body.append('        <support email="support@example.com" homepage=%s/>' % quoteattr(base + "/"))
    body.append("        <images>")
    for n in range(1, app["screenshots"] + 1):
        body.append('          <image src=%s imagetype="1" width="720" height="720"/>'
                    % quoteattr(base + "/images/screenshots/%s-%d.png" % (app["id"], n)))
    body.append("        </images>")
    body.append("      </content>")
    body.append("    </link>")
    body.append("  </panel>")
    body.append('  <panel id="Screenshots" displayname="Screenshots" groupby="details" maxrows="100" maxcolumns="1">')
    for n in range(1, app["screenshots"] + 1):
        shot = base + "/images/screenshots/%s-%d.png" % (app["id"], n)
        body.append('    <link id=%s linktype="3" displaystyle="20" listdisplaytype="6" showicon="true" name=%s '
                    'displayname=%s subtitle=%s url=%s icon=%s ratinglevel="0" producttype="%d">'
                    % (quoteattr("%s-shot-%d" % (app["id"], n)),
                       quoteattr("%s-shot-%d" % (app["id"], n)),
                       quoteattr("Screenshot %d" % n), quoteattr(app["name"]),
                       quoteattr(shot), quoteattr(shot), app["productType"]))
        body.append('      <images><image src=%s imagetype="1" external="true" width="720" height="720"/></images>'
                    % quoteattr(shot))
        body.append('    </link>')
    body.append("  </panel>")
    body.append('  <panel id="tabs" type="9" displayname="Tabs">')
    body.append('    <link id="tab_details" linktype="9" displaystyle="20" tabgroup="details" displayname="Details" name="details"/>')
    body.append('    <link id="tab_end" linktype="8" displaystyle="20" name="end"/>')
    body.append("  </panel>")
    body.append("</page>")
    return xml_doc("\n".join(body))


def render_listing_page(page_id, pagetype, title, apps, catalog):
    # StorePage::onPage only builds the body list when it sees a type-9 panel
    # with more than one link (it creates the PageDataModel and per-tab
    # GroupDataModels there).  The linktype-9 link names the tab group that
    # the content panel's groupby attribute fills.
    body = ['<page id=%s pagetype=%s name=%s>'
            % (quoteattr(page_id), quoteattr(pagetype), quoteattr(title))]
    body.append('  <panel id="tabs" type="9" displayname="Tabs">')
    body.append('    <link id="tab_all" linktype="9" displaystyle="20" tabgroup="all" displayname="All" name="all"/>')
    body.append('    <link id="tab_end" linktype="8" displaystyle="20" name="end"/>')
    body.append("  </panel>")
    body.append('  <panel id="content_all" groupby="all" maxrows="100" maxcolumns="1">')
    for app in apps:
        seg = next(x for x in catalog["segments"] if x["productType"] == app["productType"])
        body.append("    " + link_app(catalog, seg, app))
    body.append("  </panel>")
    body.append("</page>")
    return xml_doc("\n".join(body))


def render_categorypage(catalog, cat):
    apps = [a for a in catalog["apps"] if a["category"] == cat["id"]]
    return render_listing_page(cat["id"], "categorypage", cat["title"], apps, catalog)


def render_vendorpage(catalog, vendor):
    apps = [a for a in catalog["apps"] if a["vendorId"] == vendor["id"]]
    return render_listing_page(vendor["id"], "vendorpage", vendor["name"], apps, catalog)


def render_storeconfig(catalog):
    store = catalog["store"]
    lines = ["<storeconfig>",
             '  <options name="App World Server Host Urls" producttypes="App World Server Host Urls">',
             "    <option name=\"production\">%s</option>" % escape(store["baseUrl"].split("//", 1)[1].split("/")[0]),
             "  </options>",
             '  <options name="Deep Links" producttypes="Deep Links">',
             '    <option name="usfpage" url="usfpage"><![CDATA[%2usfpage/]]></option>',
             '    <option name="contentpage" url="contentpage"><![CDATA[%2contentpage/%1/]]></option>',
             '    <option name="categorypage" url="categorypage"><![CDATA[%2categorypage/%1/]]></option>',
             '    <option name="vendorpage" url="vendorpage"><![CDATA[%2vendorpage/%1/]]></option>',
             "  </options>",
             '  <options name="Cache Times" producttypes="Cache">',
             '    <option name="response">2880</option>',
             '    <option name="images">7200</option>',
             "  </options>",
             '  <options name="Analytics Settings" producttypes="Analytics Settings">',
             '    <option name="ccl">false</option>',
             '    <option name="mixpanel">false</option>',
             "  </options>",
             "</storeconfig>"]
    return xml_doc("\n".join(lines))


def render_index(catalog):
    store = catalog["store"]
    cards = []
    for app in catalog["apps"]:
        cards.append(
            '<li><img src="images/icons/%s.png" width="48" height="48" alt="">'
            '<strong>%s</strong><span>%s &middot; %s &middot; %s</span></li>'
            % (app["id"], escape(app["name"]), escape(vendor_name(catalog, app["vendorId"])),
               escape(category_title(catalog, app["category"])), escape(app["price"])))
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;margin:2rem auto;max-width:46rem;padding:0 1rem;color:#111}
h1{margin-bottom:.2rem} .tag{color:#555;margin-top:0}
ul{list-style:none;padding:0} li{display:flex;align-items:center;gap:.8rem;padding:.6rem 0;border-bottom:1px solid #eee}
li span{color:#666;font-size:.85rem;display:block} li strong{display:block}
code{background:#f4f4f4;padding:.1rem .3rem;border-radius:4px}
</style></head><body>
<h1>%s</h1><p class="tag">%s</p>
<p>Store base: <code>%s</code></p>
<p>Machine catalog: <a href="catalog.json">catalog.json</a> &middot;
ClientAPI pages: <a href="ClientAPI/usfpage/apps.xml">ClientAPI/usfpage/apps.xml</a></p>
<ul>%s</ul>
</body></html>
""" % (escape(store["name"]), escape(store["name"]), escape(store["tagline"]),
       escape(store["baseUrl"]), "\n".join(cards))


def generate(out_dir, check=False):
    with open(os.path.join(ROOT, "catalog.json"), encoding="utf-8") as fh:
        catalog = json.load(fh)
    for app in catalog["apps"]:
        app["vendor"] = vendor_name(catalog, app["vendorId"])

    if check:
        missing = []
        for app in catalog["apps"]:
            for rel in ["images/icons/%s.png" % app["id"]] + [
                    "images/screenshots/%s-%d.png" % (app["id"], n)
                    for n in range(1, app["screenshots"] + 1)]:
                if not os.path.exists(os.path.join(out_dir, rel)):
                    missing.append(rel)
        if missing:
            print("missing generated files: %d" % len(missing), file=sys.stderr)
            return 1
        print("catalog ok: %d apps, %d vendors, %d categories"
              % (len(catalog["apps"]), len(catalog["vendors"]), len(catalog["categories"])))
        return 0

    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)

    def emit(rel, text):
        path = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    emit("catalog.json", json.dumps(catalog, indent=2) + "\n")
    emit("storeconfig.xml", render_storeconfig(catalog))
    emit("index.html", render_index(catalog))
    # The client requests these paths verbatim (no extension), so serve them
    # both extensionless and as .xml, and give usfpage/ a directory index whose
    # body is XML (GitHub Pages serves index.html for directory requests).
    stores = render_availablestores(catalog)
    emit("ClientAPI/availablestores", stores)
    emit("ClientAPI/availablestores.xml", stores)
    preloads = render_mypreloadeditems(catalog)
    emit("ClientAPI/mypreloadeditems", preloads)
    emit("ClientAPI/mypreloadeditems.xml", preloads)
    for name, text in (("mymusicitems", render_empty_locker("music", "mymusicitems", "My Music")),
                       ("myvideoitems", render_empty_locker("video", "myvideoitems", "My Video")),
                       ("myvideorentalitems", render_empty_locker("rentals", "myvideorentalitems", "My Rentals")),
                       ("myitems", render_myitems(catalog)),
                       ("mypurchasehistory", render_purchasehistory(catalog)),
                       ("mysubscriptions", render_subscriptions(catalog))):
        emit("ClientAPI/%s" % name, text)
        emit("ClientAPI/%s.xml" % name, text)
    home = render_usfpage(catalog, catalog["segments"][0])
    emit("ClientAPI/usfpage/index.html", home)
    emit("ClientAPI/usfpage/index.xml", home)
    for segment in catalog["segments"]:
        emit("ClientAPI/usfpage/%s.xml" % segment["id"], render_usfpage(catalog, segment))
    for app in catalog["apps"]:
        page = render_contentpage(catalog, app)
        emit("ClientAPI/contentpage/%s.xml" % app["id"], page)
        # the client requests contentpage/<id>/ (trailing slash), so serve a
        # directory index whose body is the XML
        emit("ClientAPI/contentpage/%s/index.html" % app["id"], page)
        write_png(os.path.join(out_dir, "images/icons/%s.png" % app["id"]),
                  ICON_SIZE, ICON_SIZE, icon_rows(catalog["apps"].index(app)))
        for n in range(1, app["screenshots"] + 1):
            write_png(os.path.join(out_dir, "images/screenshots/%s-%d.png" % (app["id"], n)),
                      SHOT_W, SHOT_H, screenshot_rows(catalog["apps"].index(app), n - 1))
    for cat in catalog["categories"]:
        emit("ClientAPI/categorypage/%s.xml" % cat["id"], render_categorypage(catalog, cat))
    for vendor in catalog["vendors"]:
        emit("ClientAPI/vendorpage/%s.xml" % vendor["id"], render_vendorpage(catalog, vendor))

    # Optional real packages, if the packaging sub-project produced any.
    pkg_src = os.path.join(ROOT, "packages")
    if os.path.isdir(pkg_src):
        shutil.copytree(pkg_src, os.path.join(out_dir, "packages"))

    print("generated %s" % out_dir)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(ROOT, "_site"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sys.exit(generate(args.out, check=args.check))


if __name__ == "__main__":
    main()
