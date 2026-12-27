# 哲学小镇 · 柱廊

## 本地开发

在 `philoagents-ui` 目录运行以下命令。开发服务器会打开 `/3d.html`。右上角可切回 Phaser 的 `/index.html`。

```sh
npm ci
npm run dev3d
```

`npm run build-nolog` 将两个入口写入 `dist/`。单独查看场景无需后端。对话、历史记录和石板需要运行本分支的 FastAPI、MongoDB 并配置模型。默认地址为 `http://localhost:8000` 和 `ws://localhost:8000`。其他端口可在入口脚本执行前设置 `window.PHILOAGENTS_API_URL` 和 `window.PHILOAGENTS_WS_URL`，并在后端允许对应前端来源。

## 验收路径

1. 开始漫游，用 WASD 或方向键移动，拖动环视。触屏使用左下摇杆。出生点身后的南门通向广场，北端为封闭彩窗。
2. 点击右上角「寻找哲学家」，选择任意一人自动走近。十二位角色的站牌只绕竖轴旋转，分布在两侧彩窗和中庭。
3. 走近后按空格，或点击画面里的人物自动走近。首次对话显示固定开场和四个选项。选择一项，再自由输入两次。检查输入期间的 WASD 和空格不会移动相机。
4. 查看「历史对白」，点击对白，选择「刻入石板」，预览后保存 1080 × 1440 PNG。关闭对话应保留位置和朝向。
5. 检查彩窗光从左上方投射到地面、远景轻微虚化、石材反光随视角变化。测试黄昏切换和俯瞰返回。

## 模块与资源

- `src/three3d/main3d.js` 管理相机、移动、碰撞、自动寻路和对话暂停。对话共用 `DialogueManager`、`SocratesPortrait`、历史面板和石板组件。对话时隐藏正在交谈的站牌，同时继续同步表情。
- `socratesBillboard.js` 管理朝向和石座，`portraitSurface.js` 预加载 `public/assets/portraits/socrates/` 下的六张 PNG，在一个平面中用 200 ms 混合两张纹理。表情名与 P0 共用，未知值回退到 calm。
- `scene.js` 提供广场、柱体和占位角色。`hall.js` 和 `hallTextures.js` 生成柱廊、彩窗和石板光影。`distanceFocus.js` 用深度图做远景柔焦。
- 后续可在 `index3d.html` 的画布上设置 `data-hall-model="assets/hall.glb"`。加载成功才替换建筑，保留独立地面、光效与碰撞。模型坐标为 Y 向上，地面 y = 0，侧墙 x = ±6，北端彩窗中心线 (x, z) 为 (0, 7)，南门中心线为 (0, 27)，柱心 x = ±3.48，z 从 7 到 27 每隔 4 个单位一根。若模型布局不同，同步调整碰撞与投影位置。

- 新增角色先载入平静立绘，在选中或开始交谈时预载该角色所有表情。3D 站牌保留呼吸和 200 ms 切换。眼睑锚点及分层遮罩仅为苏格拉底标定。

## 添加或更新人物知识

1. 12 位可玩角色统一检索英文原文。编辑 `philoagents-api/data/portrait_sources.json`，在角色 ID 下配置允许读取的英文文章。站点支持及来源筛选详见[英文知识库操作说明](philoagents-api/tools/portrait_knowledge.md)。
2. 在 `philoagents-api` 目录准备 BGE-M3 和本机 MongoDB，运行 `uv run python tools/index_english.py all`。单独更新某人可将 `all` 换为人物 ID 并加 `--refresh`。每位人物全部编码完成后才更新该人物的生效清单。原课程清库脚本无需运行。
3. 重启 API 读取新索引。中文问题直接与同一人物的英文原文做向量匹配，自动检索和 LangGraph 工具每次最多返回两段。中文摘要文件保留归档，未命中时没有中文库兜底。
4. 试问凯恩斯“所有人都不花钱会怎样”，再切换到孔子查看历史。没有跨角色共享玩家记忆。角色视角、语气、开场和四条快捷回复在 `domain/cast.py`，苏格拉底沿用原 P0 配置。

## 画质和后期

在 `philoagents-ui/src/three3d/cinemaConfig.js` 中调整默认值。三个通道各自有 `enabled` 开关。以下参数也可组合在 `3d.html` 的查询字符串中。

| 通道 | 临时关闭 | 配置项 |
| --- | --- | --- |
| 彩窗与光束辉光 | `?bloom=0` | `strength` 强度、`radius` 扩散、`threshold` 亮度阈值、`scale` 缓冲区比例 |
| 人物跟焦 | `?focus=0` | `range` 为人物之后的虚化过渡距离，`radius` 为 1080p 下的最大采样半径，`fallback` 用于人物在相机背后时 |
| 暖色与暗角 | `?grade=0` | `warmth` 色温偏移、`vignette` 边缘压暗量 |

例如 `3d.html?bloom=0&grade=0` 只保留跟焦。`?quality=low` 跳过整条后期链。浏览器报告设备内存不超过 4 GB 或逻辑核心不超过 4 个时自动直出。支持浮点渲染目标的设备可用 `?quality=high` 覆盖此判断。俯瞰时直接渲染。

## 重建苏格拉底分层贴图

已包含预处理结果，日常运行无需 FFmpeg。在仓库根目录用 Node.js 和 PATH 中的 FFmpeg 执行 `node tools/prepare-socrates.mjs`，会重新生成 `philoagents-ui/public/assets/portraits/socrates/layers/` 中的六张透明度遮罩、共用的虚化彩窗和前景光晕浮尘。原图仍由 2D 与 3D 共用。

遮罩轮廓和眼睑锚点按当前六张定稿图标定。更换立绘时一并核对脚本的 `outlines` 和 `portraitSurface.js` 中的 `landmarks`，两者都以 300 × 504 的左上角为坐标原点。静止观察 15 秒可检查呼吸和眨眼。沉思表情本身闭眼，不叠加第二次眨眼。
