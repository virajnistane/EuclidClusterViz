/*
 * "ZP vs. RS" cluster members: hovering a member of one set highlights that set and greys
 * the other.
 *
 * The two sets are the traces with meta.member_set ('zp' or 'rs'), built by
 * ClusterModalCallbacks._build_members_trace; meta.color is the set's own colour and
 * meta.shared marks galaxies that are in both sets. Plotly reports only the top marker of a
 * galaxy in both sets, so hovering one keeps the highlight as it is. Hovering a set's count
 * in the members panel ([data-member-set]) highlights it too.
 *
 * Colours are changed in the browser only (Plotly.restyle), never in the Dash figure.
 *
 * The Aladin view does the same with its own layers: the bridge in callbacks/ui_callbacks.py
 * hands over the two member layers (setAladinLayers) and Aladin's hover events. Each source
 * carries cvSet, cvShared, and its marker in the set's colour (cvCanvas) and in grey (cvGrey).
 */
(function () {
    'use strict';

    var GREY = '#c4c8cc';
    var RESTORE_MS = 150;  // so that moving between neighbouring members does not flicker

    function setOf(trace) {
        return (trace && trace.meta && trace.meta.member_set) || null;
    }

    // Set to highlight when `index` of `trace` is hovered, given the one highlighted now
    // (null when it is not a member of either set)
    function nextSet(trace, index, current) {
        var set = setOf(trace);
        return set && (trace.meta.shared || [])[index] ? current : set;
    }

    // {indices, colors} of the comparison traces whose colour must change to highlight `set`
    // (null: every set in its own colour)
    function changes(data, set) {
        var out = {indices: [], colors: []};
        // Nothing to compare with when the highlighted set is not drawn
        var drawn = (data || []).some(function (t) { return setOf(t) === set; });
        (data || []).forEach(function (trace, i) {
            var own = setOf(trace);
            if (!own) return;
            var color = (!set || !drawn || own === set) ? trace.meta.color : GREY;
            if ((trace.marker || {}).color === color) return;
            out.indices.push(i);
            out.colors.push(color);
        });
        return out;
    }

    function highlight(gd, set) {
        if (!gd || !gd.data) return;
        clearTimeout(gd.cvMemberTimer);
        gd.cvMemberSet = set;
        var c = changes(gd.data, set);
        if (!c.indices.length) return;
        window.Plotly.restyle(gd, {'marker.color': c.colors, 'marker.line.color': c.colors}, c.indices);
    }

    // The pointer is on no member: every set gets its colour back, unless a member is
    // hovered again right away
    function restoreSoon(gd) {
        clearTimeout(gd.cvMemberTimer);
        if (gd.cvMemberSet) gd.cvMemberTimer = setTimeout(function () { highlight(gd, null); }, RESTORE_MS);
    }

    function onHover(gd, event) {
        var point = event && event.points && event.points[0];
        if (!point) return;
        var trace = gd.data[point.curveNumber];
        var current = gd.cvMemberSet || null;
        var set = nextSet(trace, point.pointNumber, current);
        if (!setOf(trace)) return restoreSoon(gd);
        clearTimeout(gd.cvMemberTimer);
        if (set !== current) highlight(gd, set);
    }

    function attach(gd) {
        if (!gd || typeof gd.on !== 'function') return false;
        if (!gd.cvMemberHover) {
            gd.cvMemberHover = function (event) { onHover(gd, event); };
            gd.cvMemberUnhover = function () { restoreSoon(gd); };
            gd.addEventListener('mouseleave', function () { highlight(gd, null); });
        }
        // A new plot in the same element drops its Plotly listeners: add ours again, once
        gd.removeListener('plotly_hover', gd.cvMemberHover);
        gd.on('plotly_hover', gd.cvMemberHover);
        gd.removeListener('plotly_unhover', gd.cvMemberUnhover);
        gd.on('plotly_unhover', gd.cvMemberUnhover);
        return true;
    }

    // --- Aladin view ---
    var aladin = {layers: [], set: null, hovered: null, timer: null};

    // layers: [{set, catalog, sources}], just drawn in their own colours
    function setAladinLayers(layers) {
        clearTimeout(aladin.timer);
        aladin = {layers: layers || [], set: null, hovered: null, timer: null};
    }

    function highlightAladin(set) {
        clearTimeout(aladin.timer);
        if (set && !aladin.layers.some(function (l) { return l.set === set; })) set = null;
        if (set === aladin.set) return;
        aladin.set = set;
        aladin.layers.forEach(function (layer) {
            var own = !set || layer.set === set;
            layer.sources.forEach(function (s) { s.setImage(own ? s.cvCanvas : s.cvGrey); });
            layer.catalog.reportChange();
        });
    }

    function restoreAladinSoon() {
        clearTimeout(aladin.timer);
        if (aladin.set) aladin.timer = setTimeout(function () { highlightAladin(null); }, RESTORE_MS);
    }

    function aladinHover(source) {
        aladin.hovered = source;
        if (!source.cvSet) return restoreAladinSoon();
        clearTimeout(aladin.timer);
        if (!source.cvShared) highlightAladin(source.cvSet);
    }

    // Aladin reports the newly hovered source before the one that was left: only leaving the
    // last hovered one means that the pointer is on no marker
    function aladinHoverStop(source) {
        if (source !== aladin.hovered) return;
        aladin.hovered = null;
        restoreAladinSoon();
    }

    function graph() {
        var host = document.getElementById('cluster-plot');
        if (!host) return null;
        return host.classList.contains('js-plotly-plot') ? host : host.querySelector('.js-plotly-plot');
    }

    // Called when the figure changes; the plot may not exist yet on the first one
    function attachWhenReady(tries) {
        if (attach(graph()) || tries <= 0) return;
        setTimeout(function () { attachWhenReady(tries - 1); }, 250);
    }

    function watchCounts() {
        function onCount(on) {
            return function (event) {
                var el = event.target && event.target.closest && event.target.closest('[data-member-set]');
                if (!el) return;
                var set = on ? el.getAttribute('data-member-set') : null;
                highlight(graph(), set);
                highlightAladin(set);
            };
        }
        document.addEventListener('mouseover', onCount(true));
        document.addEventListener('mouseout', onCount(false));
        document.addEventListener('focusin', onCount(true));
        document.addEventListener('focusout', onCount(false));
    }

    var api = {GREY: GREY, nextSet: nextSet, changes: changes, highlight: highlight,
               attach: attach, attachWhenReady: attachWhenReady,
               setAladinLayers: setAladinLayers, highlightAladin: highlightAladin,
               aladinHover: aladinHover, aladinHoverStop: aladinHoverStop};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (typeof window !== 'undefined') window.cvMemberCompare = api;
    if (typeof document !== 'undefined' && document.addEventListener) watchCounts();
})();
