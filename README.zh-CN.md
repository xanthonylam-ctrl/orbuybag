# orbuybag

[English](README.md) · [资料格式](docs/catalog.md) · [模型说明](docs/model-card.md) · [参与开发](CONTRIBUTING.md)

**一款可以离线工作的中英双语奢侈品助手。** 它能按提问顺序比较两件物品，理解“那第二件呢”，也能说明哪些细节还得补证。文字演示只需 Python 3.11 或更高版本，无需 GPU、账户或 API 密钥。

![orbuybag 中文桌面界面示意](docs/layout.svg)

*界面示意图。桌面使用 Tk，纯文字功能也可以在终端使用。*

## 一分钟上手

[下载公开源码](https://github.com/xanthonylam-ctrl/orbuybag/archive/refs/heads/main.zip)，解压。Windows 用户可以双击 `start.cmd`。也可以在包含该文件的目录打开终端。

```sh
python -X utf8 -m orbuybag --demo
python -X utf8 -m orbuybag --chat
python -X utf8 -m orbuybag --gui
```

Windows 上可以把 `python` 换成 `py -3`，macOS 和 Linux 上也可以用 `python3`。没有图形界面或 Tk 时选 `--chat`。

先试试“两只双褶提包是同款，怎么只有左边那只瘪了一角？” 这个虚构案例里，右边的包还垫着衬纸。先把条件统一，再把两只包转半圈，就能观察凹陷究竟跟着包角走，还是跟着光线走。

演示收录八个原创虚构场景，包括缎面鞋色差、耳夹垂链、腕表上手、外套对格、钱包卡位、眼镜夹片和旅行箱触地。输入 `/new` 重新开始，`/exit` 退出。

## 接着问

```python
from orbuybag import create

with create(profile="text") as app:
    pair = app.ask("软皮提包底角凹陷和四轮箱触地检查，分别看什么？")
    follow = app.ask("第二件呢？", [], [pair])
    print(follow["answer"])
    print(follow["state"]["focus"])  # demo-luggage
```

上一次的回答由调用方传入。每轮只使用当前选择的照片。返回值包括答复、依据链接、建议问题、照片观察和当前资料版本对应的对话状态。

## 训练自己的小模型

```sh
python -m orbuybag.learn --output sample.obm
python -m orbuybag --model sample.obm --ask "这对流苏耳夹右边看着短一点，应该从哪里开始量？" --json
python -m orbuybag --doctor
```

文字模型从名称、问法等学习品类、主题和具体条目的匹配关系。检索会综合正式名称和神经网络预测，再从选中的资料中取出事实、操作建议和适用限制。演示默认在内存中训练一次，退出即释放。加 `--lexical` 可以只运行文字匹配。显式训练命令拒绝覆盖已有文件。

按[资料格式](docs/catalog.md)可以建立自己的本地库，标明哪些句子属于特定款号、哪些尺寸可比。请把私人资料和训练产物放在公开仓库以外。

## 按电脑余量运行

| 档位 | 单张上限 | 作用 |
| --- | ---: | --- |
| `text` | 不解码图片 | 文字对话 |
| `lite` | 400 万像素 | 逐张生成小预览 |
| `standard` | 1200 万像素 | 支持本机可选视觉编码器 |
| `performance` | 2500 万像素 | 视觉编码器最多使用四个 CPU 线程 |

默认 `--profile auto`。手选档位指定资源使用上限。内存不足时可以再次降档，读不到余量时按轻量档处理。具体条件见[模型说明](docs/model-card.md)。

安装 Pillow 和 NumPy 后可以读取静态 JPEG、PNG、WebP，核对文件重复、预览大小和过亮过暗的迹象。每轮最多六张，每张不超过 10 MiB，总计不超过 32 MiB。把示例路径换成自己有权使用的照片。照片、资料库和模型请选本机已经完整保存的文件，避免网络挂载目录与云端占位文件。

```sh
python -m pip install ".[photos]"
python -m orbuybag --image example.jpg --ask "这双鞋还要拍什么？"
```

安装依赖可能会访问软件源，离线安装请提前备好匹配的安装包。助手运行时没有联网请求，也不会自动下载模型。

## 开源范围

本仓库提供新写的助手、桌面界面、训练器、图像输入及可选编码器适配代码、虚构案例和测试。预训练权重、实际商品知识库、原始照片和在线服务均未随包发布。

本版用于辅助观察和整理问题。它不能凭照片判定真伪，不能提供即时成交估值、实时库存或代替用户作出交易决定。

```sh
python -m unittest discover -s tests -v
```

缺少图片依赖时，对应测试会跳过。参与开发请使用虚构案例和合成测试图。

[Apache-2.0 许可证](LICENSE) · [第三方说明](NOTICE)
