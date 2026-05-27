/**
 * Shared drawing utilities for Kaospendeln.
 * Used by index.html (main UI), browse.html (history), blockchain.html, wallet.html.
 */

// =========================================================================
// Rarity system (mirrors blockchain.py RARITY_TIERS)
// =========================================================================
const RARITY_TIERS = [
    {name: 'Common', zeros: 0, color: '#8b949e', bg: '#161b22'},
    {name: 'Uncommon', zeros: 1, color: '#3fb950', bg: '#0d2818'},
    {name: 'Rare', zeros: 2, color: '#58a6ff', bg: '#0c2d6b'},
    {name: 'Epic', zeros: 3, color: '#a371f7', bg: '#2d1b69'},
    {name: 'Legendary', zeros: 4, color: '#f0b90b', bg: '#3d2e00'},
    {name: 'Mythic', zeros: 5, color: '#ff6b6b', bg: '#4a0e0e'},
];

function getRarity(id) {
    const zeroCount = (id.match(/0/g) || []).length;
    let tier = RARITY_TIERS[0];
    for (const t of RARITY_TIERS) { if (zeroCount >= t.zeros) tier = t; }
    return tier;
}

// =========================================================================
// Canvas utility functions
// =========================================================================

/**
 * Normalize points: center and scale to [-1, 1] range.
 */
function normalizePoints(points) {
    if (points.length === 0) return [];
    const xs = points.map(p => p.x);
    const ys = points.map(p => p.y);
    const meanX = xs.reduce((a, b) => a + b, 0) / xs.length;
    const meanY = ys.reduce((a, b) => a + b, 0) / ys.length;
    const centered = points.map(p => ({ x: p.x - meanX, y: p.y - meanY, t: p.t }));
    const maxAbs = Math.max(...centered.map(p => Math.max(Math.abs(p.x), Math.abs(p.y))), 0.001);
    return centered.map(p => ({ x: p.x / maxAbs, y: p.y / maxAbs, t: p.t }));
}

/**
 * Size a canvas to match its parent element at devicePixelRatio.
 */
function sizeCanvas(canvas) {
    const rect = canvas.parentElement.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;
    canvas.width = rect.width * devicePixelRatio;
    canvas.height = rect.height * devicePixelRatio;
    const ctx = canvas.getContext('2d');
    ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
}

/**
 * Convert normalized coordinates to canvas pixel coordinates (centered, 85% fill).
 */
function toCanvasCoord(canvas, nx, ny) {
    const w = canvas.width / devicePixelRatio;
    const h = canvas.height / devicePixelRatio;
    const size = Math.min(w, h) * 0.85;
    return {
        cx: w / 2 + nx * (size / 2),
        cy: h / 2 + ny * (size / 2)
    };
}

/**
 * Progress-based color (blue→red hue shift).
 */
function progressColor(progress, opacity) {
    const hue = (1 - progress) * 240;
    return `hsla(${hue}, 85%, 60%, ${opacity})`;
}

/**
 * Convert a hex color to rgba with the given opacity.
 */
function hexWithOpacity(hex, opacity) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return `rgba(${r}, ${g}, ${b}, ${opacity})`;
}

// =========================================================================
// Trail drawing
// =========================================================================

/**
 * Draw a smooth curved trail on a canvas context using quadratic bezier curves.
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

// =========================================================================
// High-level draw modes (used identically in all pages)
// =========================================================================

/**
 * Draw a static trail map (full recording, color = time progress).
 * Clears the canvas and draws the entire trail.
 * @param {HTMLCanvasElement} canvas
 * @param {Array} pts - normalized points
 * @param {string} [bgColor] - optional background color (e.g. rarity tint)
 */
function drawStaticTrailMap(canvas, pts, bgColor) {
    sizeCanvas(canvas);
    const ctx = canvas.getContext('2d');
    const w = canvas.width / devicePixelRatio;
    const h = canvas.height / devicePixelRatio;
    if (bgColor) {
        ctx.fillStyle = bgColor;
        ctx.fillRect(0, 0, w, h);
    } else {
        ctx.clearRect(0, 0, w, h);
    }
    if (pts.length < 2) return;

    const coordFn = (pt) => toCanvasCoord(canvas, pt.x, pt.y);
    drawSmoothTrail(ctx, pts, coordFn, (i, total) => {
        const progress = i / (total - 1);
        return { color: progressColor(progress, 0.8), width: 1.5 };
    });
}

/**
 * Start a looping playback animation on a canvas.
 * Returns a cancel function to stop it.
 */
function startPlaybackAnimation(canvas, pts, duration) {
    sizeCanvas(canvas);
    let animId = null;
    const startTime = performance.now();
    const trailLen = 200;

    function frame() {
        const ctx = canvas.getContext('2d');
        const w = canvas.width / devicePixelRatio;
        const h = canvas.height / devicePixelRatio;
        ctx.clearRect(0, 0, w, h);

        const elapsed = (performance.now() - startTime) / 1000;
        const progress = (elapsed % duration) / duration;
        const headIdx = Math.floor(progress * (pts.length - 1));

        // Draw trail
        const start = Math.max(0, headIdx - trailLen);
        const segment = pts.slice(start, headIdx + 1);
        if (segment.length >= 2) {
            const coordFn = (pt) => toCanvasCoord(canvas, pt.x, pt.y);
            drawSmoothTrail(ctx, segment, coordFn, (i, total) => {
                const gp = (start + i) / pts.length;
                const lp = i / total;
                return { color: progressColor(gp, 0.15 + lp * 0.7), width: 0.5 + lp * 2.5 };
            });
        }

        // Head dot
        if (headIdx < pts.length) {
            const head = toCanvasCoord(canvas, pts[headIdx].x, pts[headIdx].y);
            ctx.beginPath();
            ctx.arc(head.cx, head.cy, 5, 0, Math.PI * 2);
            ctx.fillStyle = progressColor(progress, 1);
            ctx.shadowColor = progressColor(progress, 1);
            ctx.shadowBlur = 8;
            ctx.fill();
            ctx.shadowBlur = 0;
        }

        // Progress bar
        ctx.fillStyle = 'rgba(255,255,255,0.1)';
        ctx.fillRect(8, h - 14, w - 16, 2);
        ctx.fillStyle = progressColor(progress, 0.7);
        ctx.fillRect(8, h - 14, (w - 16) * progress, 2);

        animId = requestAnimationFrame(frame);
    }
    frame();

    // Return cancel function
    return () => { if (animId) cancelAnimationFrame(animId); };
}

// =========================================================================
// Postcard drawing (used by browse detail and index overlay)
// =========================================================================

/**
 * Draw a postcard-style trail on a canvas.
 * @param {HTMLCanvasElement} canvas
 * @param {Array} pts - normalized points
 * @param {Object} opts - { fillSize: 0.8, centerY: 0.5, branding: true }
 */
function drawPostcard(canvas, pts, opts = {}) {
    const { fillSize = 0.8, centerY = 0.5, branding = true } = opts;
    sizeCanvas(canvas);
    const ctx = canvas.getContext('2d');
    const w = canvas.width / devicePixelRatio;
    const h = canvas.height / devicePixelRatio;
    ctx.fillStyle = '#1a1a2e';
    ctx.fillRect(0, 0, w, h);
    if (pts.length < 2) return;
    const size = Math.min(w, h) * fillSize;
    const cx = w / 2;
    const cy = h * centerY;
    const coordFn = (pt) => ({ cx: cx + pt.x * (size / 2), cy: cy + pt.y * (size / 2) });
    drawSmoothTrail(ctx, pts, coordFn, (i, total) => {
        const progress = i / (total - 1);
        const hue = (1 - progress) * 240;
        return { color: `hsla(${hue}, 80%, 58%, 0.85)`, width: 2 };
    });
    if (branding) {
        ctx.fillStyle = 'rgba(255,255,255,0.3)';
        ctx.font = '11px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('KAOSPENDELN', w / 2, h - 12);
    }
}

/**
 * Generate a high-res print postcard and trigger download.
 * @param {Object} rec - recording data with .points, .id, .timestamp
 * @param {Object} opts - { logoFenomen, logoSick } preloaded Image objects
 */
function downloadPrintPostcard(rec, opts = {}) {
    const pts = normalizePoints(rec.points);
    const pw = 1240;
    const ph = 1748;
    const printCanvas = document.createElement('canvas');
    printCanvas.width = pw;
    printCanvas.height = ph;
    const ctx = printCanvas.getContext('2d');

    // Background
    ctx.fillStyle = '#1a1a2e';
    ctx.fillRect(0, 0, pw, ph);

    // Border
    ctx.strokeStyle = 'rgba(88, 166, 255, 0.3)';
    ctx.lineWidth = 4;
    ctx.strokeRect(40, 40, pw - 80, ph - 80);

    // Draw trail centered in upper portion
    const artSize = Math.min(pw, ph) * 0.6;
    const cx = pw / 2;
    const cy = ph * 0.4;
    const coordFn = (pt) => ({ cx: cx + pt.x * (artSize / 2), cy: cy + pt.y * (artSize / 2) });
    drawSmoothTrail(ctx, pts, coordFn, (i, total) => {
        const progress = i / (total - 1);
        const hue = (1 - progress) * 240;
        return { color: `hsla(${hue}, 80%, 58%, 0.9)`, width: 3 };
    });

    // Title text
    ctx.fillStyle = 'rgba(255,255,255,0.7)';
    ctx.font = 'bold 48px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('KAOSPENDELN', pw / 2, ph * 0.73);

    // Unique ID
    ctx.fillStyle = 'rgba(88,166,255,0.85)';
    ctx.font = 'bold 80px monospace';
    ctx.fillText(`#${rec.id}`, pw / 2, ph * 0.73 + 90);

    // Date
    const date = new Date(rec.timestamp * 1000);
    ctx.fillStyle = 'rgba(255,255,255,0.35)';
    ctx.font = '28px sans-serif';
    ctx.fillText(date.toLocaleString('sv-SE'), pw / 2, ph * 0.73 + 135);

    // Subtitle
    ctx.fillStyle = 'rgba(255,255,255,0.3)';
    ctx.font = '24px sans-serif';
    ctx.fillText('Ditt unika mönster \u2014 Your unique pattern', pw / 2, ph * 0.88);

    // Logos at bottom
    const logoY = ph * 0.91;
    const logoH = 50;
    const { logoFenomen, logoSick } = opts;
    if (logoFenomen && logoFenomen.complete && logoFenomen.naturalWidth) {
        const aspect = logoFenomen.naturalWidth / logoFenomen.naturalHeight;
        const lw = logoH * aspect;
        ctx.drawImage(logoFenomen, pw / 2 - lw - 20, logoY, lw, logoH);
    }
    if (logoSick && logoSick.complete && logoSick.naturalWidth) {
        const aspect = logoSick.naturalWidth / logoSick.naturalHeight;
        const lw = logoH * aspect;
        ctx.drawImage(logoSick, pw / 2 + 20, logoY, lw, logoH);
    }

    // Download as PNG
    printCanvas.toBlob(blob => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `kaospendeln_postcard_${rec.id}.png`;
        a.click();
        URL.revokeObjectURL(url);
    }, 'image/png');
}

/**
 * Generate a blockchain certificate image and trigger download.
 * Uses the same Canvas trail rendering as the postcard for visual consistency.
 * @param {Object} rec - recording data with .points, .id, .timestamp
 * @param {Object} block - block data with .index, .recording_hash, .previous_hash, .miner_address, .difficulty
 * @param {Object} opts - { logoFenomen, logoSick } preloaded Image objects
 */
function downloadCertificate(rec, block, opts = {}) {
    const pts = normalizePoints(rec.points);
    const pw = 800;
    const ph = 1000;
    const canvas = document.createElement('canvas');
    canvas.width = pw;
    canvas.height = ph;
    const ctx = canvas.getContext('2d');

    const rarity = getRarity(rec.id);
    const rarityColor = rarity.color;

    // Background
    ctx.fillStyle = '#0d1117';
    ctx.fillRect(0, 0, pw, ph);

    // --- Header ---
    ctx.fillStyle = '#58a6ff';
    ctx.font = 'bold 28px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('KAOSPENDELN', pw / 2, 50);

    ctx.fillStyle = '#8c8ca0';
    ctx.font = '16px sans-serif';
    ctx.fillText(`Block #${block.index}`, pw / 2, 78);

    // Rarity badge
    ctx.fillStyle = rarityColor;
    ctx.font = 'bold 20px sans-serif';
    ctx.fillText(`✦ ${rarity.name.toUpperCase()} ✦`, pw / 2, 110);

    // Decorative accent line
    ctx.strokeStyle = rarityColor;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(pw / 2 - 60, 124);
    ctx.lineTo(pw / 2 + 60, 124);
    ctx.stroke();

    // --- Art area ---
    const artTop = 140;
    const artSize = 600;
    const artLeft = (pw - artSize) / 2;

    // Art background with border
    ctx.strokeStyle = '#283246';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(artLeft - 4, artTop - 4, artSize + 8, artSize + 8, 12);
    ctx.stroke();

    ctx.fillStyle = '#1a1a2e';
    ctx.beginPath();
    ctx.roundRect(artLeft, artTop, artSize, artSize, 10);
    ctx.fill();

    // Draw trail (same as postcard)
    const trailSize = artSize * 0.85;
    const cx = pw / 2;
    const cy = artTop + artSize / 2;
    const coordFn = (pt) => ({ cx: cx + pt.x * (trailSize / 2), cy: cy + pt.y * (trailSize / 2) });
    drawSmoothTrail(ctx, pts, coordFn, (i, total) => {
        const progress = i / (total - 1);
        const hue = (1 - progress) * 240;
        return { color: `hsla(${hue}, 80%, 58%, 0.9)`, width: 3 };
    });

    // --- Footer ---
    const footerY = artTop + artSize + 24;

    // Recording ID
    ctx.fillStyle = rarityColor;
    ctx.font = 'bold 24px monospace';
    ctx.textAlign = 'center';
    ctx.fillText(rec.id, pw / 2, footerY);

    // Zeros info
    const zeros = (rec.id.match(/0/g) || []).length;
    ctx.fillStyle = '#646e82';
    ctx.font = '16px sans-serif';
    ctx.fillText(`${zeros} zero${zeros !== 1 ? 's' : ''} in hash`, pw / 2, footerY + 28);

    // Hash (truncated)
    if (block.recording_hash) {
        ctx.fillStyle = '#4a5568';
        ctx.font = '11px monospace';
        ctx.fillText(block.recording_hash, pw / 2, footerY + 52);
    }

    // Logos at bottom
    const logoY = ph - 60;
    const logoH = 40;
    const { logoFenomen, logoSick } = opts;
    if (logoSick && logoSick.complete && logoSick.naturalWidth) {
        const aspect = logoSick.naturalWidth / logoSick.naturalHeight;
        const lw = logoH * aspect;
        ctx.drawImage(logoSick, pw / 2 - lw - 15, logoY, lw, logoH);
    }
    if (logoFenomen && logoFenomen.complete && logoFenomen.naturalWidth) {
        const aspect = logoFenomen.naturalWidth / logoFenomen.naturalHeight;
        const lw = logoH * aspect;
        ctx.drawImage(logoFenomen, pw / 2 + 15, logoY, lw, logoH);
    }

    // Download
    canvas.toBlob(blob => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `kaospendeln_certificate_block${block.index}_${rec.id}.png`;
        a.click();
        URL.revokeObjectURL(url);
    }, 'image/png');
}

// =========================================================================
// HTML utility helpers
// =========================================================================

/**
 * Returns HTML for a recording ID with zeros highlighted in a given color.
 * @param {string} id - the recording/hex ID
 * @param {string} color - CSS color for zeros
 * @returns {string} HTML string
 */
function highlightZeros(id, color) {
    return id.split('').map(ch =>
        ch === '0' ? `<span style="color:${color};font-weight:bold">${ch}</span>` : ch
    ).join('');
}

/**
 * Returns HTML for a rarity badge span.
 * @param {Object} rarity - { name, color, bg }
 * @param {Object} opts - { mined: false, prefix: '' }
 * @returns {string} HTML string
 */
function rarityBadgeHtml(rarity, opts = {}) {
    const { mined = false, prefix = '' } = opts;
    const icon = mined ? '⛏️ ' : '';
    return `<span class="rarity-badge" style="background:${rarity.color};color:#000;">${icon}${prefix}${rarity.name}</span>`;
}
