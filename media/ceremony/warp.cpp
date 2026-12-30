// 비싼 렌더링은 몇 장만 하고, 그 사이의 장면은 거리 값을 이용해 두 장을 옮겨 붙여 만든다.
// g++ -O3 -march=native -ffast-math -fopenmp warp.cpp -o warp
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <string>
#include <vector>
using std::vector;
struct V { double x, y, z; };
static V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static V operator*(V a, double s) { return {a.x * s, a.y * s, a.z * s}; }
static double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static int W, H;
struct View {
  V eye, right, up, fwd; double tan, open; std::string path; vector<float> px;
  void read() { for (V* v : {&eye, &right, &up, &fwd}) std::cin >> v->x >> v->y >> v->z; std::cin >> tan >> open; }
  V world(double x, double y, double z) const { return eye + (fwd + right * ((x / W * 2 - 1) * tan) + up * ((1 - y / H * 2) * tan * H / W)) * z; }
  V screen(V p) const { V q = p - eye; double z = dot(q, fwd); return {(dot(q, right) / z / tan + 1) * W / 2, (1 - dot(q, up) / z / tan * W / H) * H / 2, z}; }
  const float* at(int x, int y) const { return &px[(size_t(std::clamp(y, 0, H - 1)) * W + std::clamp(x, 0, W - 1)) * 5]; }
};
// 문짝은 경첩을 축으로 함께 돈다. 0은 움직이지 않는 부분, -1과 1은 왼쪽과 오른쪽 문짝.
static V turn(V p, int side, double a) { V h{side * 8., 2.6, 0}, q = p - h; a *= -side; return h + V{q.x * std::cos(a) - q.y * std::sin(a), q.x * std::sin(a) + q.y * std::cos(a), q.z}; }
static int part(V p, double open) {
  for (int side : {-1, 1}) { V q = turn(p, side, -open) - V{side * 8., 2.6, 8.3}; double in = -side * q.x; if (in > .03 && in < 7.99 && q.y > -1.5 && q.y < 1.2 && q.z > .05 && q.z < 28.1) return side; }
  return 0;
}
int main() {
  std::cin >> W >> H; View keys[2]; int n; std::string out;
  while (std::cin >> n) {
    View now; double share; now.read(); std::cin >> share;
    for (int k = 0; k < n; k++) { std::string path; keys[k].read(); std::cin >> path; if (path != keys[k].path) { keys[k].path = path; keys[k].px.resize(size_t(W) * H * 5); FILE* f = fopen(path.c_str(), "rb"); if (!f || fread(keys[k].px.data(), 4, keys[k].px.size(), f) != keys[k].px.size()) return 1; fclose(f); } }
    std::cin >> out;
    vector<float> sum(size_t(W) * H * 5), weight(size_t(W) * H), spare(size_t(W) * H * 5), spareweight(size_t(W) * H), dist(size_t(W) * H, 1e9f);
    vector<float> depths[2]; vector<signed char> sides[2];
    for (int k = 0; k < n; k++) {
      const View& key = keys[k]; vector<float>& depth = depths[k]; vector<signed char>&kind = sides[k], kinds(size_t(W) * H, 0); depth.assign(size_t(W) * H, 1e9f); kind.assign(size_t(W) * H, 0);
      // 1. 원본의 점마다 새 화면에서의 자리와 거리를 구해 작은 사각형으로 채운다.
#pragma omp parallel for
      for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) if (key.at(x, y)[3] > .5f) kinds[size_t(y) * W + x] = part(key.world(x + .5, y + .5, key.at(x, y)[4]), key.open);
#pragma omp parallel for schedule(static)
      for (int band = 0; band < 8; band++) for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        const float* s = key.at(x, y); if (s[3] < .5f) continue;
        int side = kinds[size_t(y) * W + x]; V box[2];
        for (int c = 0; c < 2; c++) { V p = key.world(x + c * 1.0, y + c * 1.0, s[4]); if (side) p = turn(turn(p, side, -key.open), side, now.open); box[c] = now.screen(p); }
        if (box[0].z < .5 || box[1].z < .5) continue;
        double grow = .35; int x0 = std::floor(std::min(box[0].x, box[1].x) - grow), x1 = std::ceil(std::max(box[0].x, box[1].x) + grow), y0 = std::floor(std::min(box[0].y, box[1].y) - grow), y1 = std::ceil(std::max(box[0].y, box[1].y) + grow);
        int top = band * H / 8, low = (band + 1) * H / 8; float z = (box[0].z + box[1].z) / 2;
        for (int v = std::max(y0, top); v < std::min(y1, low); v++) for (int u = std::max(x0, 0); u < std::min(x1, W); u++) { size_t i = size_t(v) * W + u; if (z < depth[i]) { depth[i] = z; kind[i] = side; } }
      }
      // 2. 가까이 다가가면서 벌어진 틈을 메운다. 양쪽에 모두 면이 있는 빈 점만 뒤쪽 면의 거리로 채운다.
      vector<float> filled = depth; const int reach = 14 * W / 1600;
#pragma omp parallel for
      for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        size_t i = size_t(y) * W + x; if (depth[i] < 1e8f) continue;
        for (int way = 0; way < 2; way++) { size_t hit[2] = {i, i}; for (int s = 0; s < 2; s++) for (int r = 1; r <= reach; r++) { int u = x + (way ? 0 : s ? r : -r), v = y + (way ? s ? r : -r : 0); if (u < 0 || v < 0 || u >= W || v >= H) break; size_t j = size_t(v) * W + u; if (depth[j] < 1e8f) { hit[s] = j; break; } }
          if (hit[0] != i && hit[1] != i) { size_t j = depth[hit[0]] > depth[hit[1]] ? hit[0] : hit[1]; filled[i] = depth[j]; kind[i] = kind[j]; break; } }
      }
      depth = filled;
    }
    for (int k = 0; k < n; k++) {
      // 3. 새 화면의 점에서 거꾸로 원본을 찾아 읽는다. 가장자리는 옆의 거리를 빌려 매끈하게 만든다.
      const View& key = keys[k]; double share_ = n == 1 ? 1 : k ? share : 1 - share; const vector<float>& depth = depths[k]; const vector<signed char>& kind = sides[k];
#pragma omp parallel for
      for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        size_t i = size_t(y) * W + x; float z = depth[i]; int side = kind[i];
        if (z > 1e8f) for (int v = -2; v < 3; v++) for (int u = -2; u < 3; u++) { int a = x + u, b = y + v; if (a < 0 || b < 0 || a >= W || b >= H) continue; size_t j = size_t(b) * W + a; if (depth[j] < z) { z = depth[j]; side = kind[j]; } }
        if (z > 1e8f) {  // 이 원본에는 없다. 원본의 화면 밖이라서 없는 것이면 세지 않는다.
          float other = n > 1 ? depths[1 - k][i] : 1e9f; V s = key.screen(now.world(x + .5, y + .5, other < 1e8f ? other : 1e5));
          if (s.z > 0 && s.x > 2 && s.y > 2 && s.x < W - 2 && s.y < H - 2) weight[i] += share_;
          continue;
        }
        V p = now.world(x + .5, y + .5, z); if (side) p = turn(turn(p, side, -now.open), side, key.open);
        V s = key.screen(p); double fx = s.x - .5, fy = s.y - .5; if (s.z < .1) continue; int ix = std::floor(fx), iy = std::floor(fy); fx -= ix; fy -= iy;
        double inside = std::clamp(std::min({s.x, W - s.x, s.y, H - s.y}) / 12 + .02, 0., 1.);
        if (s.x < -1 || s.y < -1 || s.x > W + 1 || s.y > H + 1) continue;
        float got[5] = {0}, far = 0; 
        double cx[4], cy[4]; auto cubic = [](double t, double* c) { c[0] = ((-.5 * t + 1) * t - .5) * t; c[1] = (1.5 * t - 2.5) * t * t + 1; c[2] = ((-1.5 * t + 2) * t + .5) * t; c[3] = (.5 * t - .5) * t * t; }; cubic(fx, cx); cubic(fy, cy);
        float lo[4] = {1e9f, 1e9f, 1e9f, 1e9f}, hi[4] = {0};
        for (int v = 0; v < 4; v++) for (int u = 0; u < 4; u++) { const float* q = key.at(ix + u - 1, iy + v - 1); for (int c = 0; c < 4; c++) { got[c] += q[c] * cx[u] * cy[v]; if (u % 3 && v % 3) { lo[c] = std::min(lo[c], q[c]); hi[c] = std::max(hi[c], q[c]); } } }
        for (int c = 0; c < 4; c++) got[c] = std::clamp(got[c], lo[c], hi[c]);
        dist[i] = std::min(dist[i], z); const float* q = key.at(ix + (fx > .5), iy + (fy > .5)); if (q[3] > .5f) far = std::fabs(q[4] - s.z) / s.z;
        double w = share_ * inside, good = far < .02 ? 1 : .02; if (good < 1) { for (int c = 0; c < 4; c++) spare[i * 5 + c] += got[c] * w; spareweight[i] += w; continue; }
        for (int c = 0; c < 4; c++) sum[i * 5 + c] += got[c] * w; weight[i] += w;
      }
    }
#pragma omp parallel for
    for (size_t i = 0; i < size_t(W) * H; i++) {
      float *s = &sum[i * 5], w = weight[i]; if (w < 1e-4f && spareweight[i] > 0) { s = &spare[i * 5]; w = spareweight[i]; }
      for (int c = 0; c < 4; c++) sum[i * 5 + c] = w > 0 ? s[c] / w : 0; sum[i * 5 + 4] = dist[i];
    }
    FILE* f = fopen(out.c_str(), "wb"); fwrite(sum.data(), 4, sum.size(), f); fclose(f); puts(out.c_str()); fflush(stdout);
  }
}
