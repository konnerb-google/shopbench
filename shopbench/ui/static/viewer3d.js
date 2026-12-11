/* ==========================================================================
   ShopBench 3D Studio Viewport (viewer3d.js)
   - Zero-dependency, 60fps High-DPI Perspective 3D Timber & Hardware Engine
   - Interactive 360° Orbit Drag, Wheel Zoom, Pan, Auto-Turntable & Explode
   - Smooth Parametric Interpolation when chat or sliders change dimensions
   ========================================================================== */

(function () {
  "use strict";

  const WOOD_PALETTES = {
    pine: { base: [235, 212, 174], edge: "rgba(128, 96, 56, 0.42)" },
    douglas_fir: { base: [215, 160, 108], edge: "rgba(110, 68, 34, 0.45)" },
    western_red_cedar: { base: [188, 108, 72], edge: "rgba(92, 42, 22, 0.48)" },
    white_oak: { base: [198, 171, 132], edge: "rgba(98, 78, 52, 0.45)" },
    maple: { base: [239, 224, 196], edge: "rgba(136, 112, 78, 0.40)" },
    walnut: { base: [104, 71, 52], edge: "rgba(42, 26, 18, 0.58)" },
    baltic_birch_plywood: { base: [232, 216, 184], edge: "rgba(124, 102, 68, 0.44)" },
    steel: { base: [52, 58, 64], edge: "rgba(20, 24, 28, 0.7)" },
    brass: { base: [198, 162, 78], edge: "rgba(102, 78, 24, 0.6)" },
    stud_ghost: { base: [210, 195, 172], edge: "rgba(140, 128, 112, 0.25)", alpha: 0.26 }
  };

  const LIGHT_DIR = normalize3([0.52, 0.78, 0.34]);

  function normalize3(v) {
    const len = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / len, v[1] / len, v[2] / len];
  }

  function dot3(a, b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function shadeColor(rgb, normal, alphaOverride) {
    const nl = Math.max(0, dot3(normal, LIGHT_DIR));
    const ambient = 0.56;
    const diffuse = 0.48 * nl;
    const factor = Math.min(1.14, ambient + diffuse);
    const r = Math.round(Math.min(255, rgb[0] * factor));
    const g = Math.round(Math.min(255, rgb[1] * factor));
    const b = Math.round(Math.min(255, rgb[2] * factor));
    if (alphaOverride != null && alphaOverride < 1) {
      return `rgba(${r}, ${g}, ${b}, ${alphaOverride})`;
    }
    return `rgb(${r}, ${g}, ${b})`;
  }

  /**
   * Create subdivided 3D rectangular prism boxes so painter's depth sorting
   * stays clean at all 360-degree viewing angles.
   */
  function addBox(boxes, cx, cy, cz, sx, sy, sz, materialKey) {
    const maxSeg = 10.0;
    const nx = Math.max(1, Math.min(6, Math.ceil(sx / maxSeg)));
    const nz = Math.max(1, Math.min(4, Math.ceil(sz / maxSeg)));
    const ny = Math.max(1, Math.min(4, Math.ceil(sy / 14.0)));

    const dx = sx / nx;
    const dy = sy / ny;
    const dz = sz / nz;

    const x0 = cx - sx / 2;
    const y0 = cy - sy / 2;
    const z0 = cz - sz / 2;

    for (let ix = 0; ix < nx; ix++) {
      for (let iy = 0; iy < ny; iy++) {
        for (let iz = 0; iz < nz; iz++) {
          boxes.push({
            cx: x0 + (ix + 0.5) * dx,
            cy: y0 + (iy + 0.5) * dy,
            cz: z0 + (iz + 0.5) * dz,
            sx: dx,
            sy: dy,
            sz: dz,
            mat: materialKey,
            outerMinX: ix === 0,
            outerMaxX: ix === nx - 1,
            outerMinY: iy === 0,
            outerMaxY: iy === ny - 1,
            outerMinZ: iz === 0,
            outerMaxZ: iz === nz - 1
          });
        }
      }
    }
  }

  /**
   * Build parametric 3D assembly parts (coordinates in inches, Y is up).
   */
  function buildAssemblyGeometry(spec, explode) {
    const boxes = [];
    const guides = [];
    const w = Math.max(12, Number(spec.width_in || 36));
    const d = Math.max(4, Number(spec.depth_in || 10));
    const h = Math.max(8, Number(spec.height_in || 24));
    const t = Math.max(0.5, Number(spec.thickness_in || 1.5));
    const tiers = Math.max(1, Math.min(6, Math.round(Number(spec.tiers || 2))));
    const wood = WOOD_PALETTES[spec.species] ? spec.species : "douglas_fir";
    const ex = explode * 6.5;

    const arch = spec.archetype || "shelves";

    if (arch === "shelves") {
      // Faint architectural wall studs at 16" OC behind shelves
      const wallZ = -d / 2 - 0.75 - ex * 0.6;
      const studSpan = w > 40 ? [-16, 0, 16] : [-12, 12];
      const wallH = Math.max(26, tiers * 12 + 8);
      studSpan.forEach((sxPos) => {
        if (Math.abs(sxPos) <= w / 2 + 4) {
          addBox(boxes, sxPos, 0, wallZ - 1.75, 1.5, wallH, 3.5, "stud_ghost");
        }
      });

      const spacingY = tiers === 1 ? 0 : Math.min(13.5, h / Math.max(1, tiers - 1));
      const startY = -((tiers - 1) * spacingY) / 2;

      for (let i = 0; i < tiers; i++) {
        const y = startY + i * spacingY + (i - (tiers - 1) / 2) * ex * 0.45;
        const shelfZ = ex * 0.85;
        // Timber shelf plank
        addBox(boxes, 0, y, shelfZ, w, t, d, wood);

        if (spec.floating) {
          // Concealed internal wall cleat
          const cleatZ = -d / 2 + 1.0 - ex * 0.4;
          addBox(boxes, 0, y, cleatZ, w - 3, Math.max(0.75, t * 0.65), 1.5, "pine");
        } else {
          // Matte black steel L-brackets aligned to studs
          studSpan.forEach((bx) => {
            if (Math.abs(bx) <= w / 2 - 2) {
              const brktY = y - t / 2 - ex * 0.35;
              const brktZ = -ex * 0.25;
              // Horizontal arm under plank
              addBox(boxes, bx, brktY - 0.18, brktZ - 0.4, 1.3, 0.32, d * 0.82, "steel");
              // Vertical arm against wall
              addBox(boxes, bx, brktY - 3.4, -d / 2 + 0.2 - ex * 0.25, 1.3, 6.8, 0.32, "steel");
              // Lag screw heads
              addBox(boxes, bx, brktY - 2.0, -d / 2 + 0.55 + ex * 0.3, 0.45, 0.45, 0.5, "brass");
            }
          });
        }
      }

      return {
        boxes,
        guides,
        bounds: { w, d: d + 4, h: Math.max(16, (tiers - 1) * spacingY + t + 8), dimY: startY - 4 }
      };
    }

    if (arch === "planter") {
      const legSize = 3.2;
      const legH = h;
      const boxH = Math.min(h * 0.58, tiers * 5.5);
      const topY = legH / 2;
      const bottomBoxY = topY - boxH;
      const slatCount = Math.max(2, tiers);
      const slatH = (boxH - (slatCount - 1) * 0.2) / slatCount;

      const lx = w / 2 - legSize / 2;
      const lz = d / 2 - legSize / 2;

      // 4x4 Cedar Corner Posts
      [
        [-lx, -lz],
        [lx, -lz],
        [-lx, lz],
        [lx, lz]
      ].forEach(([px, pz]) => {
        addBox(
          boxes,
          px + Math.sign(px) * ex * 0.35,
          0,
          pz + Math.sign(pz) * ex * 0.35,
          legSize,
          legH,
          legSize,
          wood
        );
      });

      // Front & Back Long Slats
      for (let s = 0; s < slatCount; s++) {
        const sy = bottomBoxY + slatH / 2 + s * (slatH + 0.2) + s * ex * 0.18;
        addBox(boxes, 0, sy, d / 2 - t / 2 + ex * 0.9, w - legSize * 0.4, slatH, t, wood);
        addBox(boxes, 0, sy, -d / 2 + t / 2 - ex * 0.9, w - legSize * 0.4, slatH, t, wood);
        // Left & Right Short End Slats
        addBox(boxes, -w / 2 + t / 2 - ex * 0.9, sy, 0, t, slatH, d - legSize * 0.4, wood);
        addBox(boxes, w / 2 - t / 2 + ex * 0.9, sy, 0, t, slatH, d - legSize * 0.4, wood);
      }

      // Short-span slatted drainage floor
      const floorSlats = Math.max(4, Math.floor((w - legSize * 2) / 5.8));
      const innerW = w - legSize * 2 - 1;
      for (let f = 0; f < floorSlats; f++) {
        const fx = -innerW / 2 + (f + 0.5) * (innerW / floorSlats);
        addBox(boxes, fx, bottomBoxY + 0.5 + ex * 0.65, 0, 4.6, 0.75, d - legSize * 1.2, wood);
      }

      return {
        boxes,
        guides,
        bounds: { w, d, h: legH, dimY: -legH / 2 }
      };
    }

    if (arch === "rack") {
      const postSize = 2.5;
      const lx = w / 2 - postSize / 2;
      const lz = d / 2 - postSize / 2;
      [
        [-lx, -lz],
        [lx, -lz],
        [-lx, lz],
        [lx, lz]
      ].forEach(([px, pz]) => {
        addBox(boxes, px + Math.sign(px) * ex * 0.4, 0, pz + Math.sign(pz) * ex * 0.4, postSize, h, postSize, wood);
      });

      for (let i = 0; i < tiers; i++) {
        const frac = tiers === 1 ? 0.5 : i / (tiers - 1);
        const sy = -h / 2 + 4 + frac * (h - 6) + (i - (tiers - 1) / 2) * ex * 0.35;
        addBox(boxes, 0, sy, 0, w, t, d, wood);
      }
      return { boxes, guides, bounds: { w, d, h, dimY: -h / 2 } };
    }

    // Default freestanding furniture: `bench` or `table` / `desk`
    const topY = h / 2 - t / 2;
    // Two-plank edge-joined top so explode view shows joinery!
    const rearD = d * 0.62;
    const frontD = d * 0.38;
    addBox(boxes, 0, topY + ex * 0.85, -d / 2 + rearD / 2 - ex * 0.18, w, t, rearD - 0.08, wood);
    addBox(
      boxes,
      0,
      topY + ex * 0.85,
      d / 2 - frontD / 2 + ex * 0.18,
      w,
      t,
      frontD - 0.08,
      arch === "bench" && spec.species === "douglas_fir" ? "western_red_cedar" : wood
    );

    // Dowel pins visible when exploded!
    if (explode > 0.06) {
      [-w * 0.3, 0, w * 0.3].forEach((dx) => {
        addBox(boxes, dx, topY + ex * 0.85, -d / 2 + rearD, 0.45, 0.45, 2.2, "maple");
      });
    }

    const legInset = Math.min(3.5, w * 0.08);
    const legH = h - t;
    const legY = -t / 2;

    if (arch === "table") {
      // 4 sturdy tapered/square legs + apron rails
      const legW = 2.6;
      const lx = w / 2 - legInset - legW / 2;
      const lz = d / 2 - 2.0 - legW / 2;
      [
        [-lx, -lz],
        [lx, -lz],
        [-lx, lz],
        [lx, lz]
      ].forEach(([px, pz]) => {
        addBox(boxes, px + Math.sign(px) * ex * 0.4, legY, pz + Math.sign(pz) * ex * 0.4, legW, legH, legW, wood);
      });
      // Upper apron stretcher
      addBox(boxes, 0, topY - 2.2, -lz, w - legInset * 2 - legW, 3.2, 1.0, wood);
    } else {
      // Waterfall slab legs + lower shoe shelf (`bench`)
      const slabX = w / 2 - legInset - t / 2;
      addBox(boxes, -slabX - ex * 0.7, legY, 0, t, legH, d * 0.9, wood);
      addBox(boxes, slabX + ex * 0.7, legY, 0, t, legH, d * 0.9, wood);

      if (tiers >= 2) {
        const shelfY = -h / 2 + 4.8 - ex * 0.3;
        addBox(boxes, 0, shelfY, 0, slabX * 2 - t, 0.85, d * 0.68, "pine");
      }
    }

    return { boxes, guides, bounds: { w, d, h, dimY: -h / 2 } };
  }

  class ShopBenchViewer3D {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");

      // Camera spherical coordinates + inertia
      this.yaw = -0.62;
      this.pitch = 0.38;
      this.zoom = 1.0;
      this.panX = 0;
      this.panY = 0;
      this.velYaw = 0;
      this.velPitch = 0;

      this.autoSpin = true;
      this.showDimensions = true;
      this.targetExplode = 0.0;
      this.currentExplode = 0.0;

      this.isDragging = false;
      this.dragMode = "orbit";
      this.lastX = 0;
      this.lastY = 0;

      // Current & target parametric model for smooth 60fps morphing
      this.targetSpec = {
        archetype: "shelves",
        title: '36" Wall Bookshelves',
        width_in: 36,
        depth_in: 9.25,
        height_in: 24,
        thickness_in: 1.5,
        tiers: 2,
        species: "douglas_fir",
        floating: false,
        load_lbs: 65
      };
      this.animSpec = { ...this.targetSpec };

      this._bindInteractions();
      this._resizeObserver = new ResizeObserver(() => this.resize());
      this._resizeObserver.observe(this.canvas.parentElement || this.canvas);
      this.resize();
      this._loop = this._loop.bind(this);
      requestAnimationFrame(this._loop);
    }

    setModel(newSpec) {
      if (!newSpec) return;
      const archChanged = newSpec.archetype && newSpec.archetype !== this.targetSpec.archetype;
      this.targetSpec = { ...this.targetSpec, ...newSpec };
      if (archChanged) {
        this.animSpec.archetype = this.targetSpec.archetype;
      }
      this.animSpec.species = this.targetSpec.species;
      this.animSpec.floating = Boolean(this.targetSpec.floating);
      this.animSpec.tiers = this.targetSpec.tiers;
    }

    setExplode(val) {
      this.targetExplode = Math.max(0, Math.min(1, Number(val) || 0));
    }

    setAutoSpin(enabled) {
      this.autoSpin = Boolean(enabled);
    }

    setShowDimensions(enabled) {
      this.showDimensions = Boolean(enabled);
    }

    resetCamera() {
      this.yaw = -0.62;
      this.pitch = 0.38;
      this.zoom = 1.0;
      this.panX = 0;
      this.panY = 0;
      this.velYaw = 0;
      this.velPitch = 0;
    }

    resize() {
      const rect = (this.canvas.parentElement || this.canvas).getBoundingClientRect();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      this.width = Math.max(280, rect.width);
      this.height = Math.max(240, rect.height);
      this.canvas.width = Math.round(this.width * dpr);
      this.canvas.height = Math.round(this.height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    _bindInteractions() {
      this.canvas.addEventListener("pointerdown", (e) => {
        this.isDragging = true;
        this.dragMode = e.shiftKey || e.button === 2 ? "pan" : "orbit";
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        this.velYaw = 0;
        this.velPitch = 0;
        if (this.autoSpin) {
          this.autoSpin = false;
          if (typeof this.onSpinChange === "function") this.onSpinChange(false);
        }
        this.canvas.setPointerCapture(e.pointerId);
      });

      this.canvas.addEventListener("pointermove", (e) => {
        if (!this.isDragging) return;
        const dx = e.clientX - this.lastX;
        const dy = e.clientY - this.lastY;
        this.lastX = e.clientX;
        this.lastY = e.clientY;

        if (this.dragMode === "pan") {
          this.panX += dx;
          this.panY += dy;
        } else {
          this.velYaw = dx * 0.0085;
          this.velPitch = dy * 0.0075;
          this.yaw += this.velYaw;
          this.pitch = Math.max(-0.65, Math.min(1.28, this.pitch + this.velPitch));
        }
      });

      const endDrag = () => {
        this.isDragging = false;
      };
      this.canvas.addEventListener("pointerup", endDrag);
      this.canvas.addEventListener("pointercancel", endDrag);
      this.canvas.addEventListener("contextmenu", (e) => e.preventDefault());

      this.canvas.addEventListener(
        "wheel",
        (e) => {
          e.preventDefault();
          const factor = e.deltaY > 0 ? 0.92 : 1.08;
          this.zoom = Math.max(0.5, Math.min(2.4, this.zoom * factor));
        },
        { passive: false }
      );
    }

    _projectPoint(x, y, z, scale, camDist) {
      const cy = Math.cos(this.yaw);
      const sy = Math.sin(this.yaw);
      const cp = Math.cos(this.pitch);
      const sp = Math.sin(this.pitch);

      // Rotate around Y (yaw)
      const rx = x * cy + z * sy;
      const rz = -x * sy + z * cy;

      // Rotate around X (pitch)
      const ry = y * cp - rz * sp;
      const rz2 = y * sp + rz * cp;

      const persp = camDist / Math.max(25, camDist - rz2);
      return {
        sx: this.width / 2 + this.panX + rx * scale * persp,
        sy: this.height / 2 + this.panY - ry * scale * persp,
        depth: rz2,
        rx,
        ry
      };
    }

    _loop() {
      // Smoothly interpolate dimensions & explode factor
      this.animSpec.width_in = lerp(this.animSpec.width_in, this.targetSpec.width_in, 0.16);
      this.animSpec.depth_in = lerp(this.animSpec.depth_in, this.targetSpec.depth_in, 0.16);
      this.animSpec.height_in = lerp(this.animSpec.height_in, this.targetSpec.height_in, 0.16);
      this.animSpec.thickness_in = lerp(
        this.animSpec.thickness_in,
        this.targetSpec.thickness_in,
        0.16
      );
      this.currentExplode = lerp(this.currentExplode, this.targetExplode, 0.14);

      if (!this.isDragging) {
        if (this.autoSpin) {
          this.yaw += 0.0042;
        } else {
          this.yaw += this.velYaw;
          this.pitch = Math.max(-0.65, Math.min(1.28, this.pitch + this.velPitch));
          this.velYaw *= 0.91;
          this.velPitch *= 0.91;
        }
      }

      this._render();
      requestAnimationFrame(this._loop);
    }

    _render() {
      const ctx = this.ctx;
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      ctx.clearRect(0, 0, this.width, this.height);

      const geom = buildAssemblyGeometry(this.animSpec, this.currentExplode);
      const maxSpan = Math.max(geom.bounds.w, geom.bounds.d, geom.bounds.h, 30);
      const baseScale = (Math.min(this.width, this.height) * 0.56) / maxSpan;
      const scale = baseScale * this.zoom;
      const camDist = maxSpan * 3.4;

      // Subtle architectural floor grid at bottom of model
      const floorY = geom.bounds.dimY - 1.5;
      const gridHalf = Math.ceil(maxSpan * 0.72 / 6) * 6;
      ctx.strokeStyle = isDark ? "rgba(255,255,255,0.055)" : "rgba(20, 40, 32, 0.065)";
      ctx.lineWidth = 1;
      for (let g = -gridHalf; g <= gridHalf; g += 6) {
        const p1 = this._projectPoint(g, floorY, -gridHalf, scale, camDist);
        const p2 = this._projectPoint(g, floorY, gridHalf, scale, camDist);
        ctx.beginPath();
        ctx.moveTo(p1.sx, p1.sy);
        ctx.lineTo(p2.sx, p2.sy);
        ctx.stroke();

        const q1 = this._projectPoint(-gridHalf, floorY, g, scale, camDist);
        const q2 = this._projectPoint(gridHalf, floorY, g, scale, camDist);
        ctx.beginPath();
        ctx.moveTo(q1.sx, q1.sy);
        ctx.lineTo(q2.sx, q2.sy);
        ctx.stroke();
      }

      // Soft ground contact shadow polygon
      const hw = geom.bounds.w * 0.52;
      const hd = geom.bounds.d * 0.52;
      const shadowCorners = [
        [-hw, floorY + 0.05, -hd],
        [hw, floorY + 0.05, -hd],
        [hw, floorY + 0.05, hd],
        [-hw, floorY + 0.05, hd]
      ].map(([x, y, z]) => this._projectPoint(x, y, z, scale, camDist));
      ctx.fillStyle = isDark ? "rgba(0,0,0,0.28)" : "rgba(20,25,22,0.065)";
      ctx.beginPath();
      shadowCorners.forEach((pt, i) => (i === 0 ? ctx.moveTo(pt.sx, pt.sy) : ctx.lineTo(pt.sx, pt.sy)));
      ctx.closePath();
      ctx.fill();

      // Build & backface-cull 3D quads across all subdivided boxes
      const faces = [];
      const cy = Math.cos(this.yaw);
      const sy = Math.sin(this.yaw);
      const cp = Math.cos(this.pitch);
      const sp = Math.sin(this.pitch);

      // Camera forward direction in world space (pointing towards camera)
      const camDir = [sy * cp, sp, cy * cp];

      for (const b of geom.boxes) {
        const hx = b.sx / 2;
        const hy = b.sy / 2;
        const hz = b.sz / 2;
        const pal = WOOD_PALETTES[b.mat] || WOOD_PALETTES.douglas_fir;

        const v = [
          this._projectPoint(b.cx - hx, b.cy - hy, b.cz - hz, scale, camDist), // 0
          this._projectPoint(b.cx + hx, b.cy - hy, b.cz - hz, scale, camDist), // 1
          this._projectPoint(b.cx + hx, b.cy + hy, b.cz - hz, scale, camDist), // 2
          this._projectPoint(b.cx - hx, b.cy + hy, b.cz - hz, scale, camDist), // 3
          this._projectPoint(b.cx - hx, b.cy - hy, b.cz + hz, scale, camDist), // 4
          this._projectPoint(b.cx + hx, b.cy - hy, b.cz + hz, scale, camDist), // 5
          this._projectPoint(b.cx + hx, b.cy + hy, b.cz + hz, scale, camDist), // 6
          this._projectPoint(b.cx - hx, b.cy + hy, b.cz + hz, scale, camDist) // 7
        ];

        const defs = [
          { idx: [4, 5, 6, 7], n: [0, 0, 1], outer: b.outerMaxZ }, // +Z front
          { idx: [1, 0, 3, 2], n: [0, 0, -1], outer: b.outerMinZ }, // -Z back
          { idx: [3, 2, 6, 7], n: [0, 1, 0], outer: b.outerMaxY }, // +Y top
          { idx: [4, 5, 1, 0], n: [0, -1, 0], outer: b.outerMinY }, // -Y bottom
          { idx: [5, 1, 2, 6], n: [1, 0, 0], outer: b.outerMaxX }, // +X right
          { idx: [0, 4, 7, 3], n: [-1, 0, 0], outer: b.outerMinX } // -X left
        ];

        for (const f of defs) {
          if (!f.outer) continue; // Internal seam of subdivided board — skip!
          if (pal.alpha == null && dot3(f.n, camDir) < -0.05) continue;

          const pts = f.idx.map((k) => v[k]);
          const avgDepth = (pts[0].depth + pts[1].depth + pts[2].depth + pts[3].depth) / 4;
          faces.push({
            pts,
            depth: avgDepth,
            fill: shadeColor(pal.base, f.n, pal.alpha),
            edge: pal.edge
          });
        }
      }

      // Painter's sort: back-to-front
      faces.sort((a, b) => a.depth - b.depth);

      ctx.lineJoin = "round";
      for (const face of faces) {
        ctx.beginPath();
        ctx.moveTo(face.pts[0].sx, face.pts[0].sy);
        ctx.lineTo(face.pts[1].sx, face.pts[1].sy);
        ctx.lineTo(face.pts[2].sx, face.pts[2].sy);
        ctx.lineTo(face.pts[3].sx, face.pts[3].sy);
        ctx.closePath();
        ctx.fillStyle = face.fill;
        ctx.fill();
        ctx.strokeStyle = face.edge;
        ctx.lineWidth = 0.85;
        ctx.stroke();
      }

      // 3D CAD Dimension Callout Lines
      if (this.showDimensions) {
        this._drawDimensions(ctx, geom.bounds, scale, camDist, isDark);
      }
    }

    _drawDimensions(ctx, bounds, scale, camDist, isDark) {
      const w = this.targetSpec.width_in;
      const d = this.targetSpec.depth_in;
      const y = bounds.dimY - 0.6;
      const accent = isDark ? "#82d6be" : "#145a47";
      const pillBg = isDark ? "rgba(18, 22, 20, 0.86)" : "rgba(255, 255, 255, 0.9)";
      const pillText = isDark ? "#e4e6e3" : "#1b1c1a";

      const drawDimLine = (pA, pB, label) => {
        ctx.save();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.4;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(pA.sx, pA.sy);
        ctx.lineTo(pB.sx, pB.sy);
        ctx.stroke();
        ctx.setLineDash([]);

        const mx = (pA.sx + pB.sx) / 2;
        const my = (pA.sy + pB.sy) / 2;
        ctx.font = '600 11.5px "JetBrains Mono", ui-monospace, monospace';
        const tw = ctx.measureText(label).width + 12;
        ctx.fillStyle = pillBg;
        ctx.beginPath();
        ctx.roundRect(mx - tw / 2, my - 10, tw, 20, 6);
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1;
        ctx.stroke();

        ctx.fillStyle = pillText;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(label, mx, my + 0.5);
        ctx.restore();
      };

      // Width callout along front bottom edge
      const wA = this._projectPoint(-bounds.w / 2, y, bounds.d / 2 + 2.5, scale, camDist);
      const wB = this._projectPoint(bounds.w / 2, y, bounds.d / 2 + 2.5, scale, camDist);
      drawDimLine(wA, wB, `${Number(w.toFixed(1))}" W`);

      // Depth callout along right bottom edge
      const dA = this._projectPoint(bounds.w / 2 + 2.8, y, -bounds.d / 2 + 2, scale, camDist);
      const dB = this._projectPoint(bounds.w / 2 + 2.8, y, bounds.d / 2 - 2, scale, camDist);
      drawDimLine(dA, dB, `${Number(d.toFixed(2))}" D`);
    }
  }

  window.ShopBenchViewer3D = ShopBenchViewer3D;
})();
