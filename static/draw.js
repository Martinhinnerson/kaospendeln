/**
 * Shared drawing utilities for Kaospendeln.
 * Used by both index.html (main UI) and browse.html (history page).
 */

/**
 * Draw a smooth curved trail on a canvas context using quadratic bezier curves.
 * Points are in normalized coordinates; coordFn maps (point) → {cx, cy} canvas coords.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {Array} pts - array of points with .x, .y
 * @param {Function} coordFn - (pt) => {cx, cy}
 * @param {Function} styleFn - (index, total) => {color, width}
 */
function drawSmoothTrail(ctx, pts, coordFn, styleFn) {
    if (pts.length < 2) return;

    for (let i = 1; i < pts.length; i++) {
        const style = styleFn(i, pts.length);
        const p0 = coordFn(pts[i - 1]);
        const p1 = coordFn(pts[i]);

        ctx.beginPath();
        if (i > 1 && i < pts.length - 1) {
            const pPrev = coordFn(pts[i - 2]);
            const mx0 = (pPrev.cx + p0.cx) / 2;
            const my0 = (pPrev.cy + p0.cy) / 2;
            const mx1 = (p0.cx + p1.cx) / 2;
            const my1 = (p0.cy + p1.cy) / 2;
            ctx.moveTo(mx0, my0);
            ctx.quadraticCurveTo(p0.cx, p0.cy, mx1, my1);
        } else {
            ctx.moveTo(p0.cx, p0.cy);
            ctx.lineTo(p1.cx, p1.cy);
        }
        ctx.strokeStyle = style.color;
        ctx.lineWidth = style.width;
        ctx.lineCap = 'round';
        ctx.stroke();
    }
}

/**
 * Progress-based color (blue→red hue shift).
 */
function progressColor(progress, opacity) {
    const hue = (1 - progress) * 240;
    return `hsla(${hue}, 85%, 60%, ${opacity})`;
}
