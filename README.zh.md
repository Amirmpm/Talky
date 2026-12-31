# Talky — 私密的语音转文字

**Talky** 完全在您的设备上把语音转换成文字。它基于开源引擎 [TinyASR](https://github.com/dkaraush/tinyasr)（Apache-2.0），在浏览器中运行其 WebAssembly 版本：任何音频、文字和个人数据都不会离开您的电脑。

**在线使用：** **https://talky.kanar.ir/** · Cloudflare Pages 镜像：https://talky-ddm.pages.dev/

| | |
|---|---|
| 语言 | 37 个官方 TinyASR 语言包，覆盖 75 种语言和文字（波斯语、英语、俄语优先；完整列表见应用内） |
| 处理 | 100% 本地 —— 浏览器内的 WebAssembly，不上传任何内容 |
| 模型 | 每个语言包约 30–38 MB，只下载一次，经校验后保存以供离线使用 |
| 单词回放 | 点击任意单词，即可听到录音中对应的时刻 |
| 隐私 | 无账号、无遥测、无第三方脚本 |

![Talky 的使用：录音、阅读实时文字、点击单词回放](docs/assets/talky-usage.gif)

## 本 README 的语言

[English](README.md) · [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [हिन्दी](README.hi.md) · [Türkçe](README.tr.md) · **中文**

## 功能

- **实时转写**使用官方 TinyASR 流式引擎：边说边出词，每句话都会结合完整上下文重新解码，最终文本带有标点、大小写和逐词时间戳。
- **自动语言检测**（tinylid）或您指定的固定语言；波斯语、英语、俄语一键切换。
- **单词级回放** —— 点击单词即可从它的精确时间戳开始播放录音，并高亮当前单词。
- **音频和视频文件** —— 把文件拖到页面上即可转写（内存占用受限，一小时的长文件也没有问题）。
- 停止录音后的**可选高精度最终处理**（beam 4）。
- **资料库** —— 录音和文字保存在您的设备上；可编辑、搜索、复制、分享，导出 TXT / SRT / VTT / JSON。
- **模型管理** —— 查看占用空间、删除语言包、导入 `.tzf` 模型文件、选择下载源。
- **离线** —— 模型保存后 Talky 无需网络即可工作；可作为 PWA 安装。
- **主题**（浅色/深色），波斯语和英语界面，可自定义的键盘快捷键。
- **桌面版和 Android 版** —— 见[桌面与移动端](#桌面与移动端)。

## 为什么 Talky 与官方演示一样快

Talky 使用的 WebAssembly 二进制文件和 worker 脚本与官方 TinyASR 网页演示完全相同（逐字节一致，经 sha256 校验），模型文件和音频处理链也相同，因此转写结果一致、识别速度相同。在同一台机器上的受控对比中（同一文件、同一模型、同一浏览器），引擎在 Talky 中达到 16.9 倍实时速度，在演示中为 16.1 倍。早期的 Talky 版本显得较慢，是因为装饰性的 CSS 动画占用了浏览器的合成器，使引擎线程得不到 CPU；现在 Talky 在空闲时不做任何工作（实测：3 秒空闲期间 0 毫秒 CPU）。详情：[EXECUTION_LOG.md](docs/engineering/EXECUTION_LOG.md)、[TEST_RESULTS.md](docs/engineering/TEST_RESULTS.md)。

## 使用方法

1. 打开 https://talky.kanar.ir/，选择口语语言（或保留*自动检测*）。语言包（约 35 MB）只下载一次，并在保存前校验。
2. 点击**开始录音**（或按 `R`）并开始说话。再次点击即可停止。`P` 暂停。
3. 点击转写文本中的任意单词，即可听到录音中对应的片段。
4. 在工具栏中编辑、复制、分享或导出文本。

**浏览器要求：** 支持 WebAssembly 和 AudioWorklet 的最新版 Chrome、Edge、Firefox 或 Safari。多线程推理需要 `SharedArrayBuffer`，站点通过跨源隔离响应头启用它；在不支持的浏览器中 Talky 以单线程运行（在现代电脑上仍比实时速度快数倍）。

**键盘快捷键：** `R` 开始/停止 · `P` 暂停/继续 · `/` 搜索 · `T` 主题 · `L` 界面语言 · `Esc` 关闭对话框。可在设置中修改。

## 隐私

- 音频通过 Web Audio API 采集，并在页面内的 WebAssembly worker 中识别；绝不会被上传。
- 文字和（可选的）录音只保存在您的浏览器中（localStorage / IndexedDB）。如果不想保存录音，可在设置中关闭*保留录音*；删除笔记会同时删除其录音。
- 唯一的网络请求是应用自身的文件，以及来自 TinyASR 官方来源（Hugging Face，其次是 GitHub Pages 镜像）的语言模型。没有统计分析、没有 Cookie、没有第三方脚本。
- 完整审计：[SECURITY_AUDIT.md](docs/engineering/SECURITY_AUDIT.md)。

## 桌面与移动端

- **桌面版（Linux、Windows、macOS）：** 基于同一引擎的原生 Tauri 应用 —— 系统托盘、可自定义的全局**按住说话**和**开始/停止**快捷键、带单词回放的实时文字、经校验的模型下载，以及**插入到任意应用**（剪贴板会被恢复）。Linux 版本已完成构建和测试；Windows 和 macOS 安装包由 CI 生成（[desktop/README.md](desktop/README.md)、[架构](docs/engineering/DESKTOP_ARCHITECTURE.md)），在通过测试后发布到 [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) 页面（3.0.0 安装包已发布，未签名）。
- **Android：** 原生应用，支持本地录音与识别、模型管理、编辑和单词回放。3.0.0 版的未签名 APK 已发布在 [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) 页面（由 CI 构建，尚未在设备上测试）。

## 已知限制

- 每次录音只识别一种语言；模型由自动检测或您来选择。波斯语中的英文单词由波斯语包识别（在语言包支持的情况下反之亦然），但在录音中途切换到不相关的语言会开始新的段落。
- 实时的部分单词来自贪心解码，在句子结束前可能变化；已确定的文字是结合完整上下文的结果。
- 实时文字和文件转写使用贪心解码（演示的默认设置）。可选的最终处理（beam 4）可以改善困难的录音，但会牺牲速度。
- 在存储空间紧张时，浏览器可能清除缓存的模型；「模型」对话框会显示存储是否为持久存储。
- 对于这种规模的模型，歌词和歌唱比普通说话难得多。
- 桌面版：构建未经代码签名；文字插入使用模拟按键（Linux 上仅支持 X11，不支持 Wayland），且无法保留剪贴板中复制的*文件*；文件转写仅支持 WAV。

## 开发

```
index.html            页面 + TinyASR 引擎脚本（与上游逐字节一致），以文本块形式嵌入
css/app.css           样式（浅色/深色），空闲时无动画
js/                   ES 模块：engine、recorder、transcript（模型 + 渲染器 + 播放器）、models（存储）、store、i18n、app
wasm/                 引擎的 WebAssembly 构建（单线程 / 多线程 × SIMD / relaxed SIMD）
tests/harness/        与官方演示对比的差分测试工具
tests/web/            Playwright 测试：麦克风生命周期、渲染性能、模型存储、空闲 CPU
desktop/              基于共享 Rust 核心 core/talky-core 的桌面应用（Tauri 2）
docs/engineering/     架构、测试结果、基准测试、安全审计、已知限制、任务清单和执行日志
```

本地运行：`python3 serve.py 8766`（以多线程引擎所需的跨源隔离响应头提供该目录）。测试：`tests/web/*.py`（Python 3 + Playwright）。

## 致谢与许可

Talky 是 [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr)（Apache License 2.0）网页演示的个性化版本。WebAssembly 引擎、嵌入在 `index.html` 中的 worker 脚本以及模型清单复制自上游项目；界面、录音器、转写模型、模型存储和测试由 Talky 编写。语音模型（`tinyasr`、`tinylid`、`tinypar`、Silero VAD）属于 TinyASR 项目，并从其官方来源下载；训练数据主要来自 [YODAS](https://huggingface.co/datasets/espnet/yodas3)（CC BY 3.0）。Talky 本身以 Apache License 2.0 发布（见 [LICENSE](LICENSE)）。

## 截图

| 主界面 | 录音与实时转写 |
|---|---|
| ![主界面](docs/assets/02-main-interface.png) | ![录音](docs/assets/03-recording-live-transcription.png) |

| 最终文本与单词回放 | 深色主题 |
|---|---|
| ![单词回放](docs/assets/05-word-playback.png) | ![深色](docs/assets/08-dark-theme.png) |
