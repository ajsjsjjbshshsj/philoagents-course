# 哲学小镇 3D 前端（Three.js）开发说明

分支：`feat/threejs-3d-frontend`
状态：第一版已完成，构建通过，本地静态服务 + 无头 Chrome 验证（见文末）。

## 这是什么

在原有 Phaser 2D 版之外新增的 Three.js 3D 前端，与 2D 版**并存**，共用同一个后端 API：

- `index.html` —— Phaser 2D 版（原有，未删除；主菜单新增「3D 版 · 哲学小镇」按钮跳转）
- `3d.html` —— Three.js 3D 版（新增；右上角有「2D 版」按钮跳回）

3D 场景：古希腊大理石柱廊神庙（北）+ 中世纪哥特彩窗礼拜堂（东，玫瑰窗、双尖塔、飞扶壁）
+ 半圆柱廊（西）+ 南侧拱门，围中央喷泉广场；10 位哲学家站在广场上
（苏格拉底、柏拉图、亚里士多德、笛卡尔、莱布尼茨、阿达·洛夫莱斯、图灵、乔姆斯基、塞尔、丹尼特，
与后端 `PhilosopherFactory` 的 10 个 id 一一对应）。

全部建筑与人物用 Three.js 基础几何体 + Canvas 程序化纹理搭建，**不依赖外部模型文件**，
后续可用 Maya / Blender 导出的 glTF 逐个替换（见「未完成项」）。

## 怎么启动

```bash
cd philoagents-ui
npm install
npm run dev3d        # 开发服务器并打开 /3d.html（默认 http://localhost:8080/3d.html）
# 或
npm run dev          # 打开 2D 版，主菜单点「3D 版 · 哲学小镇」
npm run build-nolog  # 生产构建到 dist/（同时产出 index.html 与 3d.html）
```

后端（可选，不启动也能看演示模式）：

```bash
cd philoagents-api
# 按 INSTALL_AND_USAGE.md 配置环境变量（QWEN_API_KEY、MongoDB Atlas 连接串等，只走环境变量，不要写进代码）
# 启动 FastAPI，默认 http://localhost:8000
```

操作：WASD / 方向键移动，Shift 疾跑，拖动环视，点击人物或底部名字自动走近对话，
靠近时按 E 交谈，Esc 关闭对话；手机左下摇杆移动、滑动环视。
右上角可切换「俯瞰」全镇与「黄昏」模式（彩窗发光、星空、火盆点亮）。

## 后端对接

与 Phaser 版完全相同的接口与会话机制，复用现有模块，未改后端任何代码：

| 接口 | 用途 | 前端模块 |
|---|---|---|
| `POST /session` | 用 player_id（UUID，存 localStorage）换签发 token | `src/services/session.js`（复用） |
| `WS /ws/chat` | 流式对话（首帧 auth，chunk 增量，`streaming:false` 收尾） | `src/services/WebSocketApiService.js`（复用） |
| `POST /chat` | HTTP 对话（WS 失败时降级；401 时清 token 重签一次） | `src/three3d/chatClient.js` |
| `GET /chat-history/{philosopher_id}` | 打开对话时加载历史（最近 12 轮） | `src/three3d/chatClient.js` |

API 地址解析复用 `src/services/apiBase.js`：`window.PHILOAGENTS_API_URL` /
`window.PHILOAGENTS_WS_URL` 可覆盖，https 下自动把主机名里的 8080 换成 8000，
本地默认 `http://localhost:8000` / `ws://localhost:8000`。部署到 Azure 时在页面里
注入 `window.PHILOAGENTS_API_URL` 指向后端域名即可，前端本身是纯静态文件。

**演示模式兜底**：后端不可达（WS 连不上且 HTTP 失败）时自动切换演示模式，
左上角出现「演示模式」徽标，回复改为本地按角色口吻的模拟文本
（`src/three3d/philosophers.js` 的 `demo` 字段），其余玩法（走近、关系值、目标）照常。
刷新页面后会重新尝试连接后端。

本地存档（localStorage `philoagents_3d_save`）：每位哲学家的关系值（每聊一轮 +1，上限 10）、
已交谈名单（驱动左上角目标与广场告示牌进度 0/3 → 6 → 10）、上次话题
（下一位哲学家的开场白会提起你和别人聊过的话，共享记忆的雏形）。

## 文件结构

```
philoagents-ui/
├── index.html                  # 2D 版入口（原有）
├── index3d.html                # 3D 版页面骨架 + HUD/对话面板样式（新增）
├── package.json                # 新增依赖 three、脚本 dev3d
├── webpack/
│   ├── config.js               # 改为双入口 main + three3d，产出 index.html / 3d.html
│   └── config.prod.js          # 同上（生产）
└── src/
    ├── main.js                 # Phaser 入口（未改）
    ├── scenes/MainMenu.js      # 主菜单新增 3D 版按钮，按钮间距微调
    ├── i18n.js                 # 新增 play3d 文案（中/英）
    ├── services/               # apiBase / session / WebSocketApiService 被 3D 版复用
    └── three3d/                # 新增：3D 前端全部代码
        ├── main3d.js           # 入口：渲染循环、漫游控制、对话 UI、关系值/目标、俯瞰/黄昏
        ├── scene.js            # 场景搭建：神庙/礼拜堂/柱廊/喷泉/告示牌/人物模型/日夜参数
        ├── philosophers.js     # 角色数据（id/名字/位置/开场白/推荐问法/演示回复）
        └── chatClient.js       # WS 流式 → HTTP 降级 → 抛 BackendUnavailable 切演示模式
```

新增角色：先在后端 `philosopher_factory.py` 注册 id，再在 `philosophers.js` 加一条
（位置 `pos` 避开喷泉半径 7 以内与建筑碰撞圈）。

## 未完成项 / 后续方向

1. **人物立绘 / 3D 模型**：现在是低多边形长袍人物 + 名牌。下一步 AI 生成统一画风立绘做站牌，
   或 Maya 建模导出 glTF 替换 `buildPhilosopherFigure`；建筑同理可逐个换 glTF。
2. **底层改进（Grok 评审那套）**：新手引导目标已有雏形；检索按角色切开、全镇共享玩家事实层、
   角色数据化、镇子目标改地图——这些在后端/数据层做，3D 前端已预留关系值与共享记忆的展示位。
3. **玩法**：关系值解锁专属对话、辩论模式（两位哲学家同场交锋）未做。
4. **性能**：three3d bundle 约 558 KiB（gzip 后更小）；阴影贴图 2048，低端手机可考虑降档。
   自动行走只有喷泉绕行航点，复杂路径（如穿柱廊）可能贴墙滑行。
5. **WS 超时重复发送**：WS 20 秒无首个 chunk 会降级 HTTP 重发，若后端其实在处理，
   可能产生两轮记录；后端正常时不会触发。
6. 2D 版 bundle 文件名由 `bundle.min.js` 变为 `main.bundle.min.js`（双入口需要），
   若有外部脚本引用旧文件名需同步修改；Dockerfile 走 `npm run build` 不受影响。

## 验证记录（2026-12-16）

- `npm install`（新增 three@0.170.0）与 `npm run build-nolog` 通过：
  产出 `dist/index.html`、`dist/3d.html`、`main.bundle.min.js`（1.17 MiB）、
  `three3d.bundle.min.js`（558 KiB），仅有原有的包体积警告。
- 本地静态服务托管 `dist/`，`3d.html` / bundle / `index.html` 均返回 200。
- 无头 Chrome（SwiftShader 软件渲染）实测：开始遮罩与场景渲染正常（神庙、喷泉、礼拜堂、
  10 位哲学家与名牌、底部名字条）；点击开始进入漫游；点名字自动走近并打开对话面板
  （含喷泉绕行）；推荐问法可点，后端未启动时自动切演示模式并给出角色口吻回复，
  关系值与目标进度更新；黄昏（彩窗发光/星空/火盆）与俯瞰切换正常。
  软件渲染帧率低，自动行走在无头环境里比真机慢得多，真机不受影响。
- 未验证：真实后端连通时的 WS 流式回复与历史加载（需 Atlas + QWEN_API_KEY 环境，
  代码路径与 Phaser 版共用同一套 session/WS 模块）；手机真机摇杆手感。
