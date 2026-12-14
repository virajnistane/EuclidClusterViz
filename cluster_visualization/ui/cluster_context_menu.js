/*
 * Standard-view helpers, injected into the page by src/cluster_dash_app.py:
 *
 * - window.cvAladinCue(fov, threshold): state of the zoom cue that tells how far the map
 *   is from the width at which the Aladin view opens (read by the overlay callback in
 *   callbacks/ui_callbacks.py).
 * - window.cvFocusCluster(ra, dec, fov): centres the map on a position at the Aladin
 *   width ([view] aladin_enter_fov). Used by the right-click menu; meant to be reused
 *   by a later "browse clusters" mode.
 * - The right-click menu on cluster markers: Zoom to cluster (zooms and selects it, as a
 *   left click), Copy RA/Dec, Tag cluster > Good / Bad / Dubious / Remove tag.
 *
 * Dash state comes in through window.cvTaggedClusters and window.cvViewSettings (mirrored
 * by a clientside callback) and goes out through dash_clientside.set_props.
 */
(function () {
    'use strict';

    var RAD = Math.PI / 180;
    // The cue appears once the map is this many times the Aladin width or narrower
    var CUE_RANGE = 4;
    // Zoom to cluster aims a little under the Aladin width, so rounding keeps it open
    var FOCUS_MARGIN = 0.98;
    var DEFAULT_ALADIN_FOV = 0.25;

    function fmtDeg(deg) {
        if (deg >= 1) return deg.toFixed(1);
        if (deg >= 0.1) return deg.toFixed(2);
        return deg.toFixed(3);
    }

    function aladinCue(fov, threshold) {
        if (!(fov > 0) || !(threshold > 0)) return {state: 'hidden', text: '', progress: 0};
        if (fov <= threshold * 1.001) {
            return {state: 'available', text: '★ Aladin view available · click to open',
                    progress: 1};
        }
        if (fov > threshold * CUE_RANGE) return {state: 'hidden', text: '', progress: 0};
        // Log scale: each halving of the width fills the bar by the same amount
        var progress = 1 - Math.log(fov / threshold) / Math.log(CUE_RANGE);
        return {
            state: 'approaching',
            text: 'View ' + fmtDeg(fov) + '° · zoom to ' + fmtDeg(threshold) +
                  '° for Aladin view',
            progress: Math.round(progress * 1000) / 1000
        };
    }

    // Axis ranges (RA axis reversed) that show `fov` degrees of sky around (ra, dec) in a
    // plot area of the given width/height ratio: the longer side spans `fov`
    // x/y scale ratio of the fixed-aspect map at `dec`: 1 deg of RA spans cos(dec) deg of
    // arc (same formula as scaleratio_for_dec in src/visualization/figures.py)
    function scaleRatioForDec(dec) {
        var r = Math.cos(Number(dec) * RAD);
        return isFinite(r) ? Math.max(r, 1e-3) : 1;
    }

    function focusRanges(ra, dec, fov, aspect) {
        aspect = aspect > 0 ? aspect : 1;
        var w = aspect >= 1 ? fov : fov * aspect;
        var h = aspect >= 1 ? fov / aspect : fov;
        var halfRa = w / 2 / scaleRatioForDec(dec);
        return {x: [ra + halfRa, ra - halfRa],
                y: [Math.max(dec - h / 2, -90), Math.min(dec + h / 2, 90)]};
    }

    // Same test as the Aladin overlay callback (callbacks/ui_callbacks.py)
    function isClusterTrace(trace) {
        if (!trace) return false;
        var name = trace.name || '';
        var meta = trace.meta || {};
        if (meta.outline || meta.links) return false;
        if (meta.kind === 'catalog' || meta.kind === 'catalog_match') return false;
        if (name.indexOf('CATRED') === 0 || name.indexOf('Members (ID') === 0) return false;
        var maskName = name.indexOf('Cutout ') === 0 ? name.slice(7) : name;
        if (maskName.indexOf('Mask overlay') === 0 || maskName.indexOf('Inverted mask overlay') === 0) {
            return false;
        }
        if (name.indexOf('in CATRED region') >= 0) return false;
        if (name.indexOf('near CATRED') >= 0 && name.indexOf(' clusters') < 0) return false;
        return name.indexOf('Merged') >= 0 || name.indexOf('PZWAV') >= 0 || name.indexOf('AMICO') >= 0;
    }

    function clusterId(point) {
        var cd = point && point.customdata;
        if (Array.isArray(cd)) cd = cd.length > 3 ? cd[3] : cd[cd.length - 1];
        return (typeof cd === 'number' && isFinite(cd)) ? Math.round(cd)
             : (typeof cd === 'string' && cd !== '' ? cd : null);
    }

    function currentTag(id) {
        if (id === null) return null;
        var rows = (typeof window !== 'undefined' && window.cvTaggedClusters) || [];
        for (var i = 0; i < rows.length; i++) {
            if (String(rows[i].ID_UNIQUE_CLUSTER) === String(id)) return rows[i].cluster_tag || null;
        }
        return null;
    }

    // Browse mode: which view a browsed cluster is shown in
    function browseFocusTarget(viewMode, hasAladin) {
        if (viewMode === 'aladin' && hasAladin) return 'aladin';
        if (viewMode === 'globe') return 'globe';
        return 'map';
    }

    var NON_TEXT_INPUT = /^(checkbox|radio|button|range|submit|reset|file|color|image)$/i;

    // j / l stay out of fields the user is typing in (inputs, dropdowns, an edited cell)
    function isTypingTarget(el) {
        if (!el) return false;
        var tag = String(el.tagName || '').toUpperCase();
        // Switches, checkboxes, radios and sliders keep focus after a click but take no text
        if (tag === 'INPUT') return !NON_TEXT_INPUT.test(String(el.type || 'text'));
        if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
        if (el.isContentEditable) return true;
        return !!(el.closest && el.closest('.Select, .dash-dropdown, .dash-cell-value'));
    }

    var api = {aladinCue: aladinCue, focusRanges: focusRanges, isClusterTrace: isClusterTrace,
               clusterId: clusterId, currentTag: currentTag,
               browseFocusTarget: browseFocusTarget, isTypingTarget: isTypingTarget,
               scaleRatioForDec: scaleRatioForDec};

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (typeof window === 'undefined' || typeof document === 'undefined') return;

    window.cvAladinCue = aladinCue;
    window.cvScaleRatio = scaleRatioForDec;  // also used by the map's settle step (callbacks/ui_callbacks.py)

    // ---------------------------------------------------------------- map helpers

    function plotDiv() {
        var host = document.getElementById('cluster-plot');
        if (!host) return null;
        return host.classList.contains('js-plotly-plot') ? host : host.querySelector('.js-plotly-plot');
    }

    function aladinFov() {
        var s = window.cvViewSettings || {};
        return s.aladin_enter_fov > 0 ? s.aladin_enter_fov : DEFAULT_ALADIN_FOV;
    }

    window.cvFocusCluster = function (ra, dec, fov) {
        var gd = plotDiv();
        if (!gd || !window.Plotly || ra == null || dec == null) return false;
        var size = gd._fullLayout && gd._fullLayout._size;
        var aspect = size && size.h > 0 ? size.w / size.h : 1;
        var rg = focusRanges(Number(ra), Number(dec), (fov > 0 ? fov : aladinFov()) * FOCUS_MARGIN, aspect);
        // A relayout event: the viewport tracker, culling and the Aladin gate follow it
        var upd = {
            'xaxis.range[0]': rg.x[0], 'xaxis.range[1]': rg.x[1], 'xaxis.autorange': false,
            'yaxis.range[0]': rg.y[0], 'yaxis.range[1]': rg.y[1], 'yaxis.autorange': false
        };
        // Fixed aspect: the RA scale for this Dec, matching the RA width set above (the
        // render-time ratio, from the catalog's median Dec, would not fit the ranges)
        var xa = gd._fullLayout && gd._fullLayout.xaxis;
        if (xa && xa.scaleanchor === 'y') upd['xaxis.scaleratio'] = scaleRatioForDec(Number(dec));
        window.Plotly.relayout(gd, upd);
        return true;
    };

    // ---------------------------------------------------------------- browse mode

    // Show a browsed cluster (callbacks/ui_callbacks.py, from browse-focus-store):
    // - Aladin view: move Aladin there at once, and move the hidden map too so the
    //   overlay callback rebuilds the Aladin markers around the new place;
    // - Globe view: back to the map, then Zoom to cluster once it is laid out;
    // - map: Zoom to cluster.
    // Each browse step bumps this; a pending globe -> map zoom for an older step gives up
    var focusSeq = 0;

    window.cvBrowseFocus = function (ra, dec, viewMode) {
        ra = Number(ra);
        dec = Number(dec);
        if (!isFinite(ra) || !isFinite(dec)) return false;
        focusSeq += 1;
        var target = browseFocusTarget(viewMode, !!window._aladinInstance);
        if (target === 'aladin') {
            try {
                window._aladinInstance.gotoRaDec(ra, dec);
                window._aladinInstance.setFov(aladinFov());
            } catch (e) { /* the map move below still rebuilds the view */ }
            window.cvFocusCluster(ra, dec);
            return true;
        }
        if (target === 'globe') {
            focusFromGlobe(ra, dec);
            return true;
        }
        return window.cvFocusCluster(ra, dec);
    };

    // The map is hidden on the globe: show it, wait until it is drawn at its real size,
    // then zoom. A plain relayout is enough here (as for the right-click Zoom to cluster):
    // switching the view sends no new map figure, and the viewport patches that follow
    // keep the ranges. The globe <-> map handoff (callbacks/sky_overview_callbacks.py)
    // would read the map's old, wide ranges from the resize relayout and hand back to
    // the globe, so its settle window is held open while the view switches.
    function focusFromGlobe(ra, dec) {
        var seq = focusSeq;
        window._cvHandoffUntil = Date.now() + 1500;
        window.dash_clientside.set_props('view-mode-store', {data: 'plotly'});
        var done = false;
        var tries = 0;
        var retrying = false;
        function go(fromRetry) {
            if (done || seq !== focusSeq) return;
            var gd = plotDiv();
            if (!gd || !gd._fullLayout || gd.offsetParent === null) {
                // One retry chain only, whichever of afterplot / the timer came first
                if (retrying && !fromRetry) return;
                retrying = true;
                if (tries++ < 30) setTimeout(function () { go(true); }, 50);
                return;
            }
            done = true;
            window._cvHandoffUntil = Date.now() + 600;
            var zoom = function () { if (seq === focusSeq) window.cvFocusCluster(ra, dec); };
            try {
                var p = window.Plotly.Plots.resize(gd);
                if (p && typeof p.then === 'function') p.then(zoom, zoom); else zoom();
            } catch (e) { zoom(); }
        }
        var gd0 = plotDiv();
        if (gd0 && typeof gd0.once === 'function') gd0.once('plotly_afterplot', function () { go(false); });
        setTimeout(function () { go(false); }, 400);
    }

    // l / j: next / previous cluster while Browse is on (window.cvBrowseOn is mirrored
    // from the switch). Arrow keys are left to the table's own cell navigation.
    document.addEventListener('keydown', function (e) {
        if (!window.cvBrowseOn || menu) return;
        if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.repeat) return;
        if (e.defaultPrevented || e.isComposing || isTypingTarget(e.target)) return;
        if (document.querySelector('.modal.show, .offcanvas.show')) return;
        var key = (e.key || '').toLowerCase();
        var delta = key === 'l' ? 1 : (key === 'j' ? -1 : 0);
        if (!delta || !window.dash_clientside) return;
        e.preventDefault();
        window.dash_clientside.set_props('browse-key-store', {data: {delta: delta, ts: Date.now()}});
    });

    // ---------------------------------------------------------------- right-click menu

    var menu = null;
    var toast = null;

    function closeMenu() {
        if (menu && menu.parentNode) menu.parentNode.removeChild(menu);
        menu = null;
    }

    function showToast(text, x, y) {
        if (toast && toast.parentNode) toast.parentNode.removeChild(toast);
        toast = document.createElement('div');
        toast.className = 'cv-ctx-toast';
        toast.setAttribute('role', 'status');
        toast.textContent = text;
        toast.style.left = x + 'px';
        toast.style.top = y + 'px';
        document.body.appendChild(toast);
        var mine = toast;
        setTimeout(function () { if (mine.parentNode) mine.parentNode.removeChild(mine); }, 1400);
    }

    function copyText(text) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(text).then(function () { return true; },
                                                           function () { return legacyCopy(text); });
        }
        return Promise.resolve(legacyCopy(text));
    }

    // Plain-HTTP pages (a remote host without TLS) have no clipboard API
    function legacyCopy(text) {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        var ok = false;
        try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
        document.body.removeChild(ta);
        return ok;
    }

    // The fields Plotly puts in clickData, so the left-click callbacks see the same point
    function clickPoint(pt) {
        return {curveNumber: pt.curveNumber, pointNumber: pt.pointNumber,
                pointIndex: pt.pointIndex != null ? pt.pointIndex : pt.pointNumber,
                x: pt.x, y: pt.y, customdata: pt.customdata,
                text: typeof pt.text === 'string' ? pt.text : undefined};
    }

    function selectCluster(point) {
        window.dash_clientside.set_props('cluster-plot', {clickData: {points: [point]}});
    }

    function item(label, icon, onPick, extraClass) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'dropdown-item cv-ctx-item' + (extraClass ? ' ' + extraClass : '');
        b.setAttribute('role', 'menuitem');
        b.innerHTML = '<i class="fas ' + icon + ' fa-fw me-2" aria-hidden="true"></i>';
        b.appendChild(document.createTextNode(label));
        if (onPick) {
            b.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                onPick(e);
            });
        }
        return b;
    }

    function openMenu(pt, x, y) {
        closeMenu();
        var point = clickPoint(pt);
        var ra = Number(pt.x), dec = Number(pt.y);
        var id = clusterId(pt);
        var tag = currentTag(id);

        menu = document.createElement('div');
        menu.className = 'dropdown-menu show cv-ctx-menu';
        menu.setAttribute('role', 'menu');

        var head = document.createElement('h6');
        head.className = 'dropdown-header cv-ctx-head';
        head.textContent = (id !== null ? 'Cluster ' + id + ' · ' : '') +
                           ra.toFixed(4) + ', ' + dec.toFixed(4);
        menu.appendChild(head);

        // Zoom to cluster also selects it (details panel + box, as a left click). Select
        // first: the point's curveNumber refers to the figure as it is now, before the
        // zoom can bring a viewport patch that rebuilds the cluster traces.
        menu.appendChild(item('Zoom to cluster', 'fa-search-plus', function () {
            closeMenu();
            selectCluster(point);
            window.cvFocusCluster(ra, dec);
        }));
        menu.appendChild(item('Copy RA, Dec', 'fa-copy', function () {
            closeMenu();
            copyText(ra.toFixed(6) + ', ' + dec.toFixed(6)).then(function (ok) {
                showToast(ok ? 'Copied ' + ra.toFixed(6) + ', ' + dec.toFixed(6) : 'Copy failed', x, y);
            });
        }));

        var sub = document.createElement('div');
        sub.className = 'cv-ctx-sub';
        var subBtn = item('Tag cluster', 'fa-tag', function () { sub.classList.toggle('open'); },
                          'cv-ctx-has-sub');
        subBtn.setAttribute('aria-haspopup', 'true');
        sub.appendChild(subBtn);
        var subMenu = document.createElement('div');
        subMenu.className = 'dropdown-menu cv-ctx-submenu';
        subMenu.setAttribute('role', 'menu');
        [['good', 'Good', 'fa-check-circle text-success'],
         ['bad', 'Bad', 'fa-times-circle text-danger'],
         ['dubious', 'Dubious', 'fa-question-circle text-warning'],
         ['none', 'Remove tag', 'fa-eraser text-secondary']].forEach(function (t) {
            var label = t[1] + (t[0] === tag ? '  ✓' : '');
            var b = item(label, t[2], function () {
                closeMenu();
                selectCluster(point);
                window.dash_clientside.set_props('cluster-context-tag',
                    {data: {tag: t[0], point: point, ts: Date.now()}});
            }, t[0] === tag ? 'active-tag' : '');
            if (t[0] === 'none' && !tag) b.disabled = true;
            subMenu.appendChild(b);
        });
        sub.appendChild(subMenu);
        menu.appendChild(sub);

        document.body.appendChild(menu);
        // Keep the menu (and its submenu) inside the window
        var r = menu.getBoundingClientRect();
        var left = Math.min(x, window.innerWidth - r.width - 4);
        var top = Math.min(y, window.innerHeight - r.height - 4);
        menu.style.left = Math.max(4, left) + 'px';
        menu.style.top = Math.max(4, top) + 'px';
        if (left + r.width * 2 > window.innerWidth) sub.classList.add('flip');
        var first = menu.querySelector('.cv-ctx-item');
        if (first) first.focus();
    }

    function hoveredCluster(gd) {
        var pts = gd && gd._hoverdata;
        if (!pts || !pts.length) return null;
        for (var i = 0; i < pts.length; i++) {
            var p = pts[i];
            var trace = p.data || (gd.data || [])[p.curveNumber];
            if (isClusterTrace(trace) && p.x != null && p.y != null) return p;
        }
        return null;
    }

    function inPlot(target) {
        return !!(target && target.closest && target.closest('#cluster-plot'));
    }

    // Right button down on a cluster: keep it from Plotly, which would treat the release
    // as a left click (or start a drag)
    document.addEventListener('mousedown', function (e) {
        if (menu && !menu.contains(e.target)) closeMenu();
        if (e.button === 2 && inPlot(e.target) && hoveredCluster(plotDiv())) e.stopPropagation();
    }, true);

    document.addEventListener('contextmenu', function (e) {
        if (!inPlot(e.target)) return;
        var pt = hoveredCluster(plotDiv());
        if (!pt) { closeMenu(); return; }      // not on a cluster: the browser's own menu
        e.preventDefault();
        e.stopPropagation();
        openMenu(pt, e.clientX, e.clientY);
    }, true);

    document.addEventListener('keydown', function (e) {
        if (!menu) return;
        if (e.key === 'Escape') { closeMenu(); return; }
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            var items = Array.prototype.filter.call(menu.querySelectorAll('.cv-ctx-item'), function (b) {
                return !b.disabled && b.offsetParent !== null;
            });
            var at = items.indexOf(document.activeElement);
            var next = e.key === 'ArrowDown' ? at + 1 : at - 1;
            if (items.length) items[(next + items.length) % items.length].focus();
            e.preventDefault();
        }
    });
    ['wheel', 'resize', 'blur'].forEach(function (ev) {
        window.addEventListener(ev, closeMenu, {passive: true});
    });
})();
