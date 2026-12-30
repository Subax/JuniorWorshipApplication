// 새벽하늘과 구름바다를 그리는 작은 렌더러. 표준 입력으로 장면과 카메라를 받고 실수 RGB 파일을 쓴다.
// g++ -O3 -march=native -ffast-math -fopenmp sky.cpp -o sky
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>
using std::vector;
struct V { float x, y, z; };
static inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline V operator*(V a, float s) { return {a.x * s, a.y * s, a.z * s}; }
static inline V operator*(V a, V b) { return {a.x * b.x, a.y * b.y, a.z * b.z}; }
static inline float dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V norm(V a) { return a * (1 / std::sqrt(dot(a, a))); }
static inline float clamp(float v, float a = 0, float b = 1) { return v < a ? a : v > b ? b : v; }
static inline float mix(float a, float b, float t) { return a + (b - a) * t; }
static inline V mix(V a, V b, float t) { return a + (b - a) * t; }
static inline float smooth(float a, float b, float v) { v = clamp((v - a) / (b - a)); return v * v * (3 - 2 * v); }
static inline float fl(float v) { return std::floor(v); }

// ---- 사방으로 이어지는 3차원 무늬 ----
static uint32_t hash(int x, int y, int z, uint32_t seed) {
  uint32_t h = seed + x * 374761393u + y * 668265263u + z * 2147483647u;
  h = (h ^ (h >> 13)) * 1274126177u; h ^= h >> 16; h *= 2246822519u; return h ^ (h >> 13);
}
static float rnd(int x, int y, int z, uint32_t s) { return hash(x, y, z, s) / 4294967296.f; }
static int wrap(int v, int n) { v %= n; return v < 0 ? v + n : v; }
static float grad(int ix, int iy, int iz, float dx, float dy, float dz, int n, uint32_t s) {
  uint32_t h = hash(wrap(ix, n), wrap(iy, n), wrap(iz, n), s);
  float a = (h & 1023) / 1023.f * 6.2831853f, z = ((h >> 10) & 1023) / 511.5f - 1, r = std::sqrt(std::fmax(0.f, 1 - z * z));
  return dx * std::cos(a) * r + dy * std::sin(a) * r + dz * z;
}
static float perlin(V p, int n, uint32_t s) {
  int x = fl(p.x), y = fl(p.y), z = fl(p.z); float a = p.x - x, b = p.y - y, c = p.z - z;
  auto q = [](float t) { return t * t * t * (t * (t * 6 - 15) + 10); };
  float u = q(a), v = q(b), w = q(c), r[2];
  for (int k = 0; k < 2; k++) r[k] = mix(mix(grad(x, y, z + k, a, b, c - k, n, s), grad(x + 1, y, z + k, a - 1, b, c - k, n, s), u),
    mix(grad(x, y + 1, z + k, a, b - 1, c - k, n, s), grad(x + 1, y + 1, z + k, a - 1, b - 1, c - k, n, s), u), v);
  return mix(r[0], r[1], w);
}
static float worley(V p, int n, uint32_t s) {
  int x = fl(p.x), y = fl(p.y), z = fl(p.z); float best = 9;
  for (int i = -1; i < 2; i++) for (int j = -1; j < 2; j++) for (int k = -1; k < 2; k++) {
    int a = wrap(x + i, n), b = wrap(y + j, n), c = wrap(z + k, n);
    V d = V{x + i + rnd(a, b, c, s), y + j + rnd(a, b, c, s + 1), z + k + rnd(a, b, c, s + 2)} - p;
    best = std::fmin(best, dot(d, d));
  }
  return 1 - clamp(std::sqrt(best));
}
template <class F> static vector<float> bake(int n, F f) {
  vector<float> out(n * n * n);
#pragma omp parallel for
  for (int z = 0; z < n; z++) for (int y = 0; y < n; y++) for (int x = 0; x < n; x++) out[(z * n + y) * n + x] = f(V{x / float(n), y / float(n), z / float(n)});
  return out;
}
const int N = 128, M = 64;
static vector<float> shape, detail;
template <int S> static inline float tile(const vector<float>& t, V p) {
  p = p * S; float fx = fl(p.x), fy = fl(p.y), fz = fl(p.z), a = p.x - fx, b = p.y - fy, c = p.z - fz;
  int x = int(fx) & (S - 1), y = int(fy) & (S - 1), z = int(fz) & (S - 1), x1 = (x + 1) & (S - 1), y1 = ((y + 1) & (S - 1)) * S, z1 = ((z + 1) & (S - 1)) * S * S;
  y *= S; z *= S * S; const float* q = t.data();
  return mix(mix(mix(q[z + y + x], q[z + y + x1], a), mix(q[z + y1 + x], q[z + y1 + x1], a), b),
             mix(mix(q[z1 + y + x], q[z1 + y + x1], a), mix(q[z1 + y1 + x], q[z1 + y1 + x1], a), b), c);
}

// ---- 장면 값 ----
static V SUN; static float LOW = -110, HIGH = 34, HILL = 85, SUNLIGHT = 1, LAMP = 0, DRIFT = 0;
static float thickness(V p, bool fine) {
  float h = (p.z - LOW) / (HIGH - LOW);
  if (h <= 0 || h >= 1) return 0;
  float far = std::sqrt(p.x * p.x + p.y * p.y);
  if (HILL > 0) h += 0.47f * (1 - smooth(HILL * .80f, HILL * 1.5f, far));  // 언덕 둘레는 구름을 낮춘다.
  if (h >= 1) return 0;
  p.x += DRIFT;
  float wide = tile<N>(shape, V{p.x / 2900, p.y / 2900, .37f});
  float cover = 1.18f - 1.22f * std::pow(h, .8f) + (wide - .5f) * .75f;
  float d = tile<N>(shape, V{p.x / 760, p.y / 760, p.z / 760}) - (1 - cover);
  if (d <= 0) return 0;
  d = d * 2.6f;
  if (fine && d < 1.1f) {
    float e = tile<M>(detail, V{p.x / 105, p.y / 105, p.z / 105}) * .62f + tile<M>(detail, V{p.y / 31, p.x / 31, p.z / 31}) * .38f;
    d -= (1 - e) * .55f * clamp(1.1f - d);
  }
  return d <= 0 ? 0 : std::fmin(d, 1.f) * .075f;
}

// 빛이 구름을 지나온 깊이를 미리 계산해 둔다. 가까운 곳은 촘촘하게, 먼 곳은 성기게.
struct Depths {
  float half, cell; int n, nz; vector<float> sun, up;
  void make(float half_, float cell_) {
    half = half_; cell = cell_; n = 2 * half / cell; float cz = std::fmin(cell, 8.f); nz = (HIGH - LOW) / cz + 1; sun.resize(n * n * nz); up.resize(n * n * nz);
#pragma omp parallel for schedule(dynamic, 4)
    for (int y = 0; y < n; y++) for (int x = 0; x < n; x++) {
      float over = 0;
      for (int z = nz - 1; z >= 0; z--) {
        V p{x * cell - half, y * cell - half, LOW + z * cz};
        over += thickness(p, false) * cz; up[(z * n + y) * n + x] = over;
        float s = 0, at = 0;
        for (int i = 0; i < 14; i++) { float step = 3.f * std::pow(1.38f, i); at += step; V q = p + SUN * (at - step * .5f); if (q.z > HIGH) break; s += thickness(q, false) * step; }
        sun[(z * n + y) * n + x] = s;
      }
    }
  }
  bool read(V p, float& s, float& u) const {
    float x = (p.x + half) / cell, y = (p.y + half) / cell, z = clamp((p.z - LOW) / (HIGH - LOW)) * (nz - 1.001f);
    if (x < 0 || y < 0 || x >= n - 1 || y >= n - 1) return false;
    int i = x, j = y, k = z; float a = x - i, b = y - j, c = z - k; size_t o = (size_t(k) * n + j) * n + i, w = n, l = size_t(n) * n;
    auto get = [&](const vector<float>& t) { return mix(mix(mix(t[o], t[o + 1], a), mix(t[o + w], t[o + w + 1], a), b), mix(mix(t[o + l], t[o + l + 1], a), mix(t[o + l + w], t[o + l + w + 1], a), b), c); };
    s = get(sun); u = get(up); return true;
  }
};
static Depths near_, far_;

static float hg(float mu, float g) { return (1 - g * g) / std::pow(1 + g * g - 2 * g * mu, 1.5f) * .0796f; }
static V sky(V d, bool disc = true) {
  float mu = dot(d, SUN), e = std::fmax(d.z, 0.f), toward = clamp(dot(norm(V{d.x, d.y, 0}), norm(V{SUN.x, SUN.y, 0})) * .5f + .5f);
  V low = mix(V{.20f, .17f, .30f}, V{1.0f, .42f, .15f}, std::pow(toward, 3.f)), mid = mix(V{.075f, .10f, .24f}, V{.22f, .17f, .30f}, std::pow(toward, 4.f)), top{.010f, .026f, .095f};
  V c = mix(low, mid, smooth(0, .20f, e)); c = mix(c, top, smooth(.08f, .78f, e));
  float near = clamp(mu); c = c + V{1.f, .55f, .22f} * (std::pow(near, 10.f) * .26f + std::pow(near, 70.f) * .75f) * SUNLIGHT;
  if (disc) c = c + V{1.f, .80f, .52f} * (std::pow(near, 1500.f) * 5 + smooth(.99975f, .99990f, mu) * 50) * SUNLIGHT;
  if (d.z > .05f) {  // 높은 새털구름
    float t = 1 / (d.z + .06f); V q{(d.x * t) * .055f + DRIFT * 4e-5f, (d.y * t) * .020f, .61f};
    float s = tile<N>(shape, q) * .6f + tile<N>(shape, V{q.x * 3.1f + q.y, q.y * 4.3f, .2f}) * .4f;
    float a = smooth(.50f, .86f, s) * smooth(.05f, .26f, d.z) * .62f;
    c = mix(c, mix(V{.16f, .13f, .26f}, V{1.7f, .74f, .36f}, std::pow(toward, 2.5f) * (1 - smooth(.25f, .95f, d.z) * .7f)), a);
  }
  if (d.z > .12f) {  // 별
    V g = d * 210.f; int x = fl(g.x), y = fl(g.y), z = fl(g.z); float r = rnd(x, y, z, 77);
    if (r > .9965f) { V o = g - V{x + .5f, y + .5f, z + .5f}; float s = std::exp(-dot(o, o) * 22) * (r - .9965f) / .0035f; c = c + V{.8f, .88f, 1.f} * (s * .9f * smooth(.12f, .6f, d.z) * (1 - toward * .6f)); }
  }
  return c;
}

int main(int argc, char** argv) {
  shape = bake(N, [](V p) {
    float f = 0, a = .5f, w = 0; for (int o = 0; o < 5; o++, a *= .52f) { int n = 4 << o; f += a * perlin(p * n, n, 11 + o); w += a; }
    float per = clamp(f / w * 1.15f + .5f), wor = worley(p * 6, 6, 5) * .6f + worley(p * 12, 12, 6) * .28f + worley(p * 24, 24, 7) * .12f;
    return clamp((per - (1 - wor) * .62f + .30f) * .86f); });
  detail = bake(M, [](V p) { return clamp(worley(p * 4, 4, 21) * .5f + worley(p * 8, 8, 22) * .3f + worley(p * 16, 16, 23) * .2f); });
  // 한 줄에 한 장면: 이름=값. "frame"이 나오면 그린다.
  std::string key; int W = 1600, H = 900; V eye{}, right{}, up{}, fwd{}; float tan_ = .5f, dense = 1, fog = 1; int round_ = 0; vector<float> made; float baked = 0; std::string gate, out; float part = 2;
  auto v = [] { V a; std::cin >> a.x >> a.y >> a.z; return a; };
  while (std::cin >> key) {
    if (key == "size") std::cin >> W >> H; else if (key == "sun") SUN = norm(v()); else if (key == "hill") std::cin >> HILL;
    else if (key == "range") std::cin >> LOW >> HIGH; else if (key == "light") std::cin >> SUNLIGHT; else if (key == "drift") std::cin >> DRIFT; else if (key == "fog") std::cin >> fog;
    else if (key == "eye") eye = v(); else if (key == "right") right = v(); else if (key == "up") up = v(); else if (key == "fwd") fwd = v(); else if (key == "tan") std::cin >> tan_;
    else if (key == "round") std::cin >> round_; else if (key == "gate") std::cin >> gate; else if (key == "step") std::cin >> dense; else if (key == "part") std::cin >> part; else if (key == "lamp") std::cin >> LAMP;
    else if (key == "frame") {
      std::cin >> out;
      const vector<float> now{SUN.x, SUN.y, SUN.z, HILL, LOW, HIGH, HILL > 0 ? DRIFT : 0}; if (made != now) { near_.make(900, 5); far_.make(9000, 45); made = now; baked = DRIFT; }  // 구름이 그대로거나 옆으로만 흘렀으면 다시 계산하지 않는다.
      vector<float> front;  // 문과 언덕: 투명도를 곱한 RGB, 투명도, 거리
      if (gate.size() && gate != "-") { front.resize(size_t(W) * H * 5); FILE* f = fopen(gate.c_str(), "rb"); if (!f || fread(front.data(), 4, front.size(), f) != front.size()) { fprintf(stderr, "gate %s\n", gate.c_str()); return 1; } fclose(f); }
      auto ray = [&](float x, float y) {
        if (round_) { float a = (x / W - .5f) * 6.2831853f, b = (.5f - y / H) * 3.14159265f; return V{std::sin(a) * std::cos(b), std::cos(a) * std::cos(b), std::sin(b)}; }
        return norm(fwd + right * ((x / W * 2 - 1) * tan_) + up * ((1 - y / H * 2) * tan_ * H / W)); };
      auto hazy = [](V d) { return mix(sky(norm(V{d.x, d.y, .028f}), false), V{.11f, .10f, .20f}, smooth(.01f, .30f, -d.z)); };
      // 구름은 부드러우므로 작게 그려서 키운다. 여덟 값: 구름 전체의 색과 투과, 문 앞까지의 색과 투과.
      int w = W / part, h = H / part; vector<float> mist(size_t(w) * h * 8);
#pragma omp parallel for schedule(dynamic, 2)
      for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
        V d = ray((x + .5f) * W / w, (y + .5f) * H / h);
        float wall = 1e9f;
        if (!front.empty()) for (int j = -3; j < 4; j++) for (int i = -3; i < 4; i++) {
          int u = clamp((x + .5f) * W / w + i, 0, W - 1), v = clamp((y + .5f) * H / h + j, 0, H - 1); const float* g = &front[(size_t(v) * W + u) * 5]; if (g[3] > .01f) wall = std::fmin(wall, g[4]); }
        if (wall < 1e8f) wall /= dot(d, fwd);
        float mu = dot(d, SUN), ph = hg(mu, .72f) * .62f + hg(mu, .25f) * .30f + hg(mu, -.25f) * .08f, ph2 = hg(mu, .35f) * .7f + .0796f * .3f;
        V haze = hazy(d);
        float t0 = 0, t1 = 14000;
        if (d.z > 1e-5f) { t0 = std::fmax(0.f, (LOW - eye.z) / d.z); t1 = std::fmin(t1, (HIGH - eye.z) / d.z); } else if (d.z < -1e-5f) { t0 = std::fmax(0.f, (HIGH - eye.z) / d.z); t1 = std::fmin(t1, (LOW - eye.z) / d.z); }
        float jit = 52.9829189f * std::fmod(.06711056f * x + .00583715f * y, 1.f); jit -= fl(jit);
        V sum{0, 0, 0}, before{0, 0, 0}; float T = 1, Tbefore = -1;
        for (float t = t0 + std::fmax(1.1f, t0 * .0085f) * dense * jit; t < t1 && T > .012f;) {
          float dt = std::fmax(1.1f, t * .0085f) * dense;
          if (Tbefore < 0 && t > wall) { Tbefore = T; before = sum; }
          V p = eye + d * t; float rho = thickness(p, t < 2600);
          if (rho > 0) {
            float s, u; const V same{p.x + DRIFT - baked, p.y, p.z}; if (!near_.read(same, s, u) && !far_.read(same, s, u)) { s = (HIGH - p.z) * .1f; u = s; }
            float powder = 1 - std::exp(-(rho * 40 + s * 1.2f));
            float direct = (std::exp(-s) * ph + std::exp(-s * .28f) * ph2 * .42f + std::exp(-s * .07f) * .0796f * .16f) * mix(powder, 1, clamp(mu * .5f + .5f)) * 12.5f;
            V light = V{1.f, .56f, .27f} * (direct * 1.9f * SUNLIGHT) + V{.13f, .18f, .38f} * (std::exp(-u * .35f) * .85f + .10f) + V{.34f, .17f, .13f} * (std::exp(-u * .12f) * .30f);
            if (LAMP > 0) { V q = p - V{0, -14, 24}; light = light + V{1.f, .62f, .28f} * (LAMP / (1 + dot(q, q) / 900) * smooth(30, -30, p.y) * std::exp(-s * .1f)); }
            float away = 1 - std::exp(-t * t / (3600.f * 3600.f) * fog - t * .00004f * fog); light = mix(light, haze, away);
            float a = 1 - std::exp(-rho * dt); sum = sum + light * (T * a); T *= 1 - a;
          }
          t += rho > 0 || t < 60 ? dt : dt * 1.7f;
        }
        if (T <= .012f) T = 0;
        if (Tbefore < 0) { Tbefore = T; before = sum; }
        float* o = &mist[(size_t(y) * w + x) * 8]; const float all[8] = {sum.x, sum.y, sum.z, T, before.x, before.y, before.z, Tbefore}; std::copy(all, all + 8, o);
      }
      vector<float> image(size_t(W) * H * 3);
#pragma omp parallel for
      for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        float fx = (x + .5f) * w / W - .5f, fy = (y + .5f) * h / H - .5f, m[8]; int ix = fl(fx), iy = fl(fy); fx -= ix; fy -= iy;
        auto at = [&](int i, int j) { return &mist[(size_t(clamp(iy + j, 0, h - 1)) * w + (round_ ? wrap(ix + i, w) : int(clamp(ix + i, 0, w - 1)))) * 8]; };
        const float *a = at(0, 0), *b = at(1, 0), *c_ = at(0, 1), *e = at(1, 1); for (int k = 0; k < 8; k++) m[k] = mix(mix(a[k], b[k], fx), mix(c_[k], e[k], fx), fy);
        V d = ray(x + .5f, y + .5f), haze = hazy(d), c = V{m[0], m[1], m[2]} + mix(haze, sky(d), smooth(.0f, .012f, d.z)) * m[3];
        const float* g = front.empty() ? nullptr : &front[(size_t(y) * W + x) * 5];
        if (g && g[3] > 0) { float away = 1 - std::exp(-g[4] / dot(d, fwd) * .00022f * fog); c = c * (1 - g[3]) + (V{m[4], m[5], m[6]} + mix(V{g[0], g[1], g[2]} * (1 / g[3]), haze, away) * m[7]) * g[3]; }
        float* o = &image[(size_t(y) * W + x) * 3]; o[0] = c.x; o[1] = c.y; o[2] = c.z;
      }
      FILE* f = fopen(out.c_str(), "wb"); fwrite(image.data(), 4, image.size(), f); fclose(f); puts(out.c_str()); fflush(stdout);
    }
  }
}
