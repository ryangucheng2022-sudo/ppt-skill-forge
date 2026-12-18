# 聊天内 16:9 矢量页面设计呈现与迭代协议

> **适用范围**：所有触发「页面设计 / 完整页面设计 / 截图优化 / 修改页面设计」的任务，确保设计阶段「先所见即所得定稿、再按需生成 PPTX」。

## 一、默认执行契约（6 条硬规范）

1. **呈现方式**：直接在聊天中展示完整的 16:9 矢量页面设计稿（`viewBox="0 0 1600 900"`），严禁仅交付裸 `.svg` 文件链接、代码块或静态图片。
2. **页面数量**：按需求弹性决定——单页、若干页或整套皆可。
3. **协作方式**：支持逐页讨论、分模块讨论、跨页结构与内容调整。
4. **修改原则**：严格**定向修改**，保留其他已确认内容与布局零改动，并在聊天中重新完整展示所有受影响的页面。
5. **品牌规范**：严格沿用 `references/style-fingerprint.md` 与 `scripts/font_sizes.json` 中已签核的品牌色板、字体、角标位置与字号白名单。
6. **交付边界**：页面设计阶段不生成 `.pptx`、`.pdf` 或离线 HTML 文件；**仅当用户明确要求“制作 PPT / 生成 PPTX / 导出 PDF”时**，才进入正式文件制作流程。

## 二、聊天内嵌矢量直显执行协议

若宿主环境支持内嵌 HTML Widget（例如 Antigravity `<agent-embed>`），避免直接贴裸 `.svg` 路径或在对话中输出大段 `<svg>` 代码，按两步执行：

1. **写入自包含 HTML 壳**：在工作/Artifact 目录写入自包含 `.html` 文件；
2. **聊天内嵌直显**：在回复正文嵌入该 HTML 文件（如 `<agent-embed src="file:///<path>/<file>.html"></agent-embed>`）。

**明确禁止**：
- 禁止只写入裸 `.svg` 文件并贴路径链接；
- 禁止用 Markdown 代码块输出 `<svg>` 充当页面设计稿；
- 禁止默认调用 AI 生图替代矢量页面设计稿；
- 禁止对内嵌顶层容器使用 `100vh` / `h-screen` / `height: 100%`（会导致内嵌视口塌陷或被裁剪）。

**样式自包含要求**：使用纯内联 `<style>`，不依赖外部 CDN；核心画布使用 `<svg viewBox="0 0 1600 900" style="width:100%;height:auto;display:block;" ...>` 实现 16:9 等比自适应且不触发横向或纵向溢出。

## 三、单页与多页展示策略

- **1–3 页（以及所有修改后的受影响页面）**：每页独立生成一个 `.html`（如 `slide_01_v1.html`），在聊天中逐页垂直展示；单帧 16:9 在聊天宽度下高度天然处于安全区间。
- **4 页及以上（整套初稿）**：在聊天中嵌入单帧 **16:9 矢量翻页画布**（如 `deck_v1.html`）：顶部保留一行紧凑切换栏（高度 `≤36px`：上一页、`P01..PNN`、下一页、当前页标题，支持键盘 `←` / `→` 切页），下方渲染当前页完整 `1600×900` SVG 画布。

## 四、多轮协作与定向修改闭环

- **版本命名约定**：单页稿使用 `slide_<NN>_v<M>.html`（例如 `slide_02_v1.html` → `slide_02_v2.html`）；整套翻页器使用 `deck_v<M>.html`。
- **定向编辑纪律**：收到修改意见时，**必须基于上一版 HTML/SVG 源码做定向编辑**，严禁整页推倒重画导致已确认模块的位置、文案、数据或配色走样；对已生成的 `.pptx` 改字时同理使用 `scripts/apply_text_edits.py` 锁版原位编辑。
- **重显受影响完整页**：修改完成后写入新版本并在聊天中重新完整展示全部受影响页面，同时列出极简改动点。

## 五、非内嵌宿主降级边界

若当前聊天宿主不支持内嵌 HTML 预览，先向用户明确说明宿主限制，再使用宿主支持的原生预览组件或渲染 PNG 对照审阅；严禁声称已在聊天中展示了完整交互页面。

---

## 附录：标准 HTML 壳模板

### 模板 A：单页直显壳（1–3 页及修改后单页重显）

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <style>
    html, body {
      margin: 0;
      padding: 0;
      background: transparent;
      font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    }
    .canvas-wrap {
      width: 100%;
      margin: 0 auto;
    }
    svg.slide-svg {
      width: 100%;
      height: auto;
      display: block;
      border-radius: 6px;
      background: #FFFFFF;
    }
  </style>
</head>
<body>
  <div class="canvas-wrap">
    <svg class="slide-svg" viewBox="0 0 1600 900" xmlns="http://www.w3.org/2000/svg"
         font-family="'Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC', sans-serif">
      <!-- 1600×900 完整页面矢量内容（品牌页眉/标题带/内容区/页脚） -->
    </svg>
  </div>
</body>
</html>
```

### 模板 B：多页翻页器壳（≥4 页整套初稿，顶部紧凑切换栏 ≤36px）

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <style>
    html, body {
      margin: 0;
      padding: 0;
      background: transparent;
      font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    }
    .deck-shell { width: 100%; }
    .deck-bar {
      height: 34px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 0 8px;
      margin-bottom: 6px;
      border-radius: 6px;
      background: rgba(128, 128, 128, 0.12);
      font-size: 12px;
      line-height: 1;
      box-sizing: border-box;
    }
    .deck-nav {
      display: flex;
      align-items: center;
      gap: 4px;
      overflow-x: auto;
      white-space: nowrap;
    }
    .deck-btn {
      border: 1px solid rgba(128, 128, 128, 0.35);
      background: transparent;
      color: inherit;
      padding: 4px 8px;
      border-radius: 4px;
      cursor: pointer;
      font-size: 12px;
    }
    .deck-btn.active {
      background: #1B365D;
      border-color: #1B365D;
      color: #FFFFFF;
      font-weight: 600;
    }
    .deck-title {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      opacity: 0.85;
    }
    .slide-panel { display: none; }
    .slide-panel.active { display: block; }
    .slide-panel svg {
      width: 100%;
      height: auto;
      display: block;
      border-radius: 6px;
      background: #FFFFFF;
    }
  </style>
</head>
<body>
  <div class="deck-shell">
    <div class="deck-bar">
      <div class="deck-nav" id="nav">
        <button class="deck-btn" id="prevBtn" type="button">‹</button>
        <button class="deck-btn" id="nextBtn" type="button">›</button>
      </div>
      <div class="deck-title" id="slideTitle">P01</div>
    </div>

    <div class="slide-panel active" data-title="P01 Cover">
      <svg viewBox="0 0 1600 900" xmlns="http://www.w3.org/2000/svg"
           font-family="'Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC', sans-serif">
        <!-- P01 SVG -->
      </svg>
    </div>
  </div>

  <script>
    (function () {
      const panels = Array.from(document.querySelectorAll('.slide-panel'));
      const nav = document.getElementById('nav');
      const nextBtn = document.getElementById('nextBtn');
      const prevBtn = document.getElementById('prevBtn');
      const titleEl = document.getElementById('slideTitle');
      let idx = 0;

      const pageBtns = panels.map((_, i) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'deck-btn';
        b.textContent = 'P' + String(i + 1).padStart(2, '0');
        b.addEventListener('click', () => show(i));
        nav.insertBefore(b, nextBtn);
        return b;
      });

      function show(n) {
        if (!panels.length) return;
        idx = (n + panels.length) % panels.length;
        panels.forEach((p, i) => p.classList.toggle('active', i === idx));
        pageBtns.forEach((b, i) => b.classList.toggle('active', i === idx));
        titleEl.textContent = panels[idx].dataset.title || ('P' + String(idx + 1).padStart(2, '0'));
      }

      prevBtn.addEventListener('click', () => show(idx - 1));
      nextBtn.addEventListener('click', () => show(idx + 1));
      window.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowLeft') show(idx - 1);
        if (e.key === 'ArrowRight') show(idx + 1);
      });
      show(0);
    })();
  </script>
</body>
</html>
```
