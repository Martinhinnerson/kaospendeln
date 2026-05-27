/**
 * Recording module — shared data model for recordings / NFTs.
 * Provides getters for rarity, URLs (certificate, trail, detail page),
 * and canvas rendering methods (thumbnail, animation, trail map).
 *
 * Depends on draw.js being loaded first.
 */

class Recording {
    constructor(data) {
        this._data = data;
        this._normalizedPoints = null;
    }

    // ---- Identity ----
    get id() { return this._data.recording_id || this._data.id; }
    get blockIndex() { return this._data.block_index ?? null; }
    get minerAddress() { return this._data.miner_address ?? null; }
    get recordingHash() { return this._data.recording_hash ?? null; }

    // ---- Metadata ----
    get timestamp() { return this._data.timestamp; }
    get duration() { return this._data.duration; }
    get pointCount() { return this._data.point_count || (this._data.points?.length ?? 0); }
    get date() { return new Date(this.timestamp * 1000); }
    get isMined() { return this.blockIndex != null; }

    // ---- Rarity ----
    get rarity() { return getRarity(this.id); }

    // ---- Points ----
    get points() { return this._data.points || null; }

    get normalizedPoints() {
        if (!this._normalizedPoints && this.points) {
            this._normalizedPoints = normalizePoints(this.points);
        }
        return this._normalizedPoints;
    }

    // ---- URLs ----
    get certificateUrl() {
        if (!this.isMined) return null;
        return `/nfts/block/${this.blockIndex}.png`;
    }

    get trailImageUrl() {
        if (!this.isMined) return null;
        return `/nfts/block/${this.blockIndex}/trail.png`;
    }

    get detailUrl() { return `/browse?id=${this.id}`; }

    // ---- Data loading ----
    async loadPoints() {
        if (this.points) return this;
        const res = await fetch(`/api/recordings/${this.id}`);
        if (!res.ok) return this;
        const data = await res.json();
        this._data.points = data.points;
        this._data.duration = data.duration;
        this._normalizedPoints = null;
        return this;
    }

    // ---- Canvas rendering ----

    /** Draw a static trail map thumbnail (full trail, color = time). */
    drawTrailMap(canvas) {
        if (!this.normalizedPoints || this.normalizedPoints.length < 2) return;
        drawStaticTrailMap(canvas, this.normalizedPoints);
    }

    /** Start looping playback animation. Returns cancel function. */
    startAnimation(canvas) {
        if (!this.normalizedPoints || this.normalizedPoints.length < 2) return () => {};
        return startPlaybackAnimation(canvas, this.normalizedPoints, this.duration || 5);
    }

    // ---- DOM helpers ----

    /** Create a thumbnail card element with canvas-rendered trail. */
    createThumbnailCard(opts = {}) {
        const { onClick, showLabel = true } = opts;
        const r = this.rarity;

        const card = document.createElement('div');
        card.className = 'nft-card';
        card.style.background = r.bg;
        card.style.borderColor = r.color + '66';

        const canvasWrap = document.createElement('div');
        canvasWrap.style.cssText = 'width:100%;aspect-ratio:1;position:relative;overflow:hidden;';
        const canvas = document.createElement('canvas');
        canvas.style.cssText = 'width:100%;height:100%;display:block;';
        canvasWrap.appendChild(canvas);
        card.appendChild(canvasWrap);

        if (showLabel) {
            const label = document.createElement('div');
            label.className = 'nft-label';
            label.style.color = r.color;
            label.innerHTML = `${r.name}<br>#${this.id}`;
            card.appendChild(label);
        }

        if (onClick) {
            card.style.cursor = 'pointer';
            card.addEventListener('click', () => onClick(this));
        }

        // Render trail after element is in the DOM
        requestAnimationFrame(() => {
            if (this.normalizedPoints && this.normalizedPoints.length >= 2) {
                this.drawTrailMap(canvas);
            }
        });

        card._recording = this;
        card._canvas = canvas;
        return card;
    }

    // ---- Factory methods ----

    static fromNft(nftData) {
        return new Recording(nftData);
    }

    static fromRecordingList(recData) {
        return new Recording(recData);
    }

    static fromDetail(detailData) {
        return new Recording(detailData);
    }
}
