# 字符网格引擎解剖

参考实现：`assets/reference-gesture-christmas.html`（单文件，1499 行）。本节按"渲染一帧的顺序"拆解，便于整套复用或部分移植。

## 1. 一帧的结构

```
paintBg()                 画渐变底色（不是黑的，深蓝 3 段渐变）
grid.code.fill(0)         清字符层
grid.depth.fill(1e9)      清深度层
drawSky()  …              各场景层依次往网格里"写字符"，z 越小越靠前
drawHUD()                 顶部文案 / 段进度，也走 putCell，保证风格统一
drawCharGrid()            一次性把网格刷成 canvas 文字
drawCamera()              （可选）摄像头小窗，纯 canvas 绘制
drawTitle()               （可选）结尾大字，用 ctx 直接画并先压暗底部
```

关键：**所有可见内容都先落进网格，最后统一由 `drawCharGrid` 输出**。唯一例外是结尾大字和摄像头窗——这两个用 canvas 直绘，因为需要渐变和圆角。

## 2. 网格与调色板

```js
const grid = { cols: 124, rows: 0, code: null, col: null, depth: null, cw: 8, ch: 14 };
const palette = [];            // 索引 -> 颜色字符串
const paletteMap = new Map();  // 颜色字符串 -> 索引

function pal(hex) {
  let i = paletteMap.get(hex);
  if (i === undefined) { i = palette.length; palette.push(hex); paletteMap.set(hex, i); }
  return i;
}
```

resize 时：`cw = W / cols`、`ch = cw * CELL_RATIO`、`rows = ceil(H / ch)`，三个数组一次性重建（`Uint16Array` 存 charCode、`Uint8Array` 存调色板索引、`Float32Array` 存深度）。

- 列数固定 = 竖屏 124 列在 1080 宽下每字约 8.7px，既能读出字符又不至于糊；屏幕更宽就调大 COLS 或用 `cols = W / 目标字宽`。
- **深度只用一个 float 层就够**，不要为每个物体单独排序：写入时比较 `z` 即可。

## 3. 写格与写串

```js
function putCell(col, row, code, ci, z) {
  col |= 0; row |= 0;
  if (col < 0 || col >= grid.cols || row < 0 || row >= grid.rows) return;
  const i = row * grid.cols + col;
  if (z !== undefined) {
    if (z > grid.depth[i]) return;   // 已有更靠前的东西，放弃
    grid.depth[i] = z;
  }
  grid.code[i] = code;
  grid.col[i] = ci;
}

function putStr(str, col, row, ci) {
  for (let i = 0; i < str.length; i++) putCell(col + i, row, str.charCodeAt(i), ci, -1e6);
}
```

`ci` 必须是 `pal()` 的返回值；**颜色字符串直接传进去会被 Uint8Array 静默存成 0**，表现为"全白"或"没颜色"。

## 4. 3D 点云投影（锥体 / 球体 / 任意旋转体）

```js
function computeStage() {
  const y0 = splitMode ? Math.floor(grid.rows * 0.5) : 0;  // 分屏时只用下半屏
  const srows = grid.rows - y0;
  const D = 340;                                            // 相机距离
  let focalX = (0.86 * grid.cols * D) / (2 * RADIUS);        // 让物体横向占 ~86% 画宽
  let focalY = focalX * (grid.cw / grid.ch);                 // 补偿字符格的高宽比
  const maxFY = (0.74 * srows * D) / HEIGHT;                 // 竖向不得超过 ~74% 画高
  if (focalY > maxFY) { focalY = maxFY; focalX = focalY * (grid.ch / grid.cw); }
  return { y0, srows, D, focalX, focalY, cx: grid.cols * 0.5,
           baseY: y0 + srows * (splitMode ? 0.75 : 0.86) };
}
```

投影（带绕 Y 自转 + 绕 X 微倾）：

```js
const xr = x0 * cs - z0 * sn, zr = x0 * sn + z0 * cs;
const yr = yy * ct - zr * st, z2 = yy * st + zr * ct;
const inv = 1 / (D + z2);
const col = (cx + xr * focalX * inv) | 0;
const row = (baseY - yr * focalY * inv) | 0;
if (z2 < grid.depth[idx]) { grid.depth[idx] = z2; grid.code[idx] = code; grid.col[idx] = ci; }
```

- `focalX` 与 `focalY` 必须分别算，因为字符格 `ch/cw ≈ 1.7`，直接用同一个焦距会横向压扁。
- 近距离（`z2 > 0`）用暗一档的颜色，等于免费的"前暗后亮"体积感。

## 5. 明暗 = 字符密度 + 字符阶梯

两层同时用：

1. 字符阶梯 `RAMP = '.,:;+*#@'`，按亮度索引，暗处是点、亮处是实心。
2. **跳过采样**：`if (Math.random() > 0.22 + 0.78 * b) continue;` —— 暗面天然更稀，这是"毛茸茸"质感的主要来源。

同一物体要做出层次（例如树的分层），靠的是**结构性的亮度差**，而不是随机噪声：裙摆固定 0.80~1.0，层底 `v<0.10` 乘 0.40 形成台阶阴影。

## 6. 序列帧点阵（手绘字符画）

参数化几何画不像生物时，直接手绘点阵，再用"区域取样"放大：

```js
// artH × artW 的 '#'/'.' 数组，K = 倍数
for (let r = 0; r < outH; r++) {
  const r0 = Math.floor(r / K), r1 = Math.min(artH - 1, Math.floor((r + 1) / K));
  for (let c = 0; c < outW; c++) {
    const c0 = Math.floor(c / K), c1 = Math.min(artW - 1, Math.floor((c + 1) / K));
    let hit = false;
    for (let rr = r0; rr <= r1 && !hit; rr++)
      for (let cc = c0; cc <= c1; cc++) if (DEER_ART[rr][cc] === '#') { hit = true; break; }
    if (!hit) continue;
    putCell(left + c, topRow + r + bob, 64, ci, -200);
  }
}
```

要点：
- 必须"块内任一亮则亮"，否则 `K<1` 缩小或非整数倍时会整行漏掉，剪影断成虚点。
- 四肢独立绘制（按帧摆动），不要塞进点阵，否则跑动像抽搐。
- 剪影外面先挖一圈暗色空格（charCode 32，z 比剪影更大），黑色背景的物体才从密集前景里跳出来。

## 7. 网格输出

```js
function drawCharGrid() {
  const cw = grid.cw, chh = grid.ch;
  ctx.font = (chh * 0.98).toFixed(1) + 'px ui-monospace, SFMono-Regular, Menlo, Consolas, "Courier New", monospace';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  let lastCi = -1;
  for (let r = 0; r < grid.rows; r++) {
    const y = r * chh + chh * 0.54, base = r * grid.cols;
    for (let c = 0; c < grid.cols; c++) {
      const i = base + c, code = grid.code[i];
      if (code === 0) continue;
      const ci = grid.col[i];
      if (ci !== lastCi) { ctx.fillStyle = palette[ci] || '#fff'; lastCi = ci; }
      ctx.fillText(chStr(code), c * cw + cw * 0.5, y);
    }
  }
}
```

只在与上一个格颜色不同时才改 `fillStyle`，15000 格也能跑满帧。`chStr()` 用 Map 缓存 `String.fromCharCode`，避免每帧造字符串。

## 8. 时间线

```js
const segStart = [0, 0, 0, 0, 0, 0, 0];
function prog(n) {                       // 第 n 段在本帧的进度 0~1，已播完返回 1
  if (seg < n) return 0;
  if (seg > n) return 1;
  return clamp((clock - segStart[n]) / CFG.TIMELINE[n - 1]);
}
```

所有动画只读 `prog(n)`，不读绝对时间——这样拖动/跳段/定格截图都不会错位；只有"待机律动"（星闪、雪、自转、鹿腿）才用 `clock`。