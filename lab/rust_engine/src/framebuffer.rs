//! Linear HDR RGB framebuffer with additive and straight-alpha source-over blending.

#[inline]
pub fn row_stride_bgr24(width: usize) -> usize {
    (width * 3 + 3) & !3
}

pub struct LinearFrameBuffer {
    pub width: usize,
    pub height: usize,
    pub r: Vec<f32>,
    pub g: Vec<f32>,
    pub b: Vec<f32>,
}

impl LinearFrameBuffer {
    pub fn new(width: usize, height: usize) -> Self {
        let n = width * height;
        Self {
            width,
            height,
            r: vec![0.0; n],
            g: vec![0.0; n],
            b: vec![0.0; n],
        }
    }

    #[inline]
    pub fn blend_additive(&mut self, idx: usize, cr: f32, cg: f32, cb: f32, weight: f32) {
        self.r[idx] += cr * weight;
        self.g[idx] += cg * weight;
        self.b[idx] += cb * weight;
    }

    #[inline]
    pub fn blend_over(&mut self, idx: usize, cr: f32, cg: f32, cb: f32, alpha: f32) {
        let inv = 1.0 - alpha;
        self.r[idx] = cr * alpha + self.r[idx] * inv;
        self.g[idx] = cg * alpha + self.g[idx] * inv;
        self.b[idx] = cb * alpha + self.b[idx] * inv;
    }

    pub fn accumulate_scaled(&mut self, other: &Self, scale: f32) {
        for i in 0..self.r.len() {
            self.r[i] += other.r[i] * scale;
            self.g[i] += other.g[i] * scale;
            self.b[i] += other.b[i] * scale;
        }
    }
}
