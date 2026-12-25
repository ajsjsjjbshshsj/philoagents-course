# 哲学小镇 · 柱廊

## 本地开发

在 `philoagents-ui` 目录运行以下命令。开发服务器会打开 `/3d.html`。右上角可切回 Phaser 的 `/index.html`。

```sh
npm ci
npm run dev3d
```

`npm run build-nolog` 将两个入口写入 `dist/`。单独查看场景无需后端。对话、历史记录和石板需要运行主分支的 FastAPI、MongoDB 并配置模型。默认地址为 `http://localhost:8000` 和 `ws://localhost:8000`。其他端口可在入口脚本执行前设置 `window.PHILOAGENTS_API_URL` 和 `window.PHILOAGENTS_WS_URL`，并在后端允许对应前端来源。

## 验收路径

1. 开始漫游，用 WASD 或方向键移动，拖动环视。触屏使用左下摇杆。两端拱门通向广场。
2. 绕苏格拉底走一圈。他的立绘只绕竖轴旋转。另 11 位为静态占位，点击不会开始对话。
3. 走近后按空格，或点击画面里的苏格拉底自动走近。首次对话显示固定开场和四个选项。选择一项，再自由输入两次。检查输入期间的 WASD 和空格不会移动相机。
4. 查看「历史对白」，点击对白，选择「刻入石板」，预览后保存 1080 × 1440 PNG。关闭对话应保留位置和朝向。
5. 检查彩窗光从左上方投射到地面、远景轻微虚化、石材反光随视角变化。测试黄昏切换和俯瞰返回。

## 模块与资源

- `src/three3d/main3d.js` 管理相机、移动、碰撞、自动寻路和对话暂停。对话共用 `DialogueManager`、`SocratesPortrait`、历史面板和石板组件。场景内只渲染一个可见的苏格拉底，对话时隐藏后方站牌，同时继续同步表情。
- `socratesBillboard.js` 预加载 `public/assets/portraits/socrates/` 下的六张 PNG，在一个平面中用 200 ms 混合两张纹理。表情名与 P0 共用，未知值回退到 calm。
- `scene.js` 提供广场、柱体和占位角色。`hall.js` 和 `hallTextures.js` 生成柱廊、彩窗和石板光影。`distanceFocus.js` 用深度图做远景柔焦。
- 后续可在 `index3d.html` 的画布上设置 `data-hall-model="assets/hall.glb"`。加载成功才替换建筑，保留独立地面、光效与碰撞。模型坐标为 Y 向上，地面 y = 0，侧墙 x = ±6，门中心 (x, z) 分别为 (0, 7) 和 (0, 27)，柱心 x = ±3.48，z 从 7 到 27 每隔 4 个单位一根。若模型布局不同，同步调整碰撞与投影位置。
