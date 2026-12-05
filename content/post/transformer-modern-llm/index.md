---
title: "深度学习（六）：现代 LLM 的 Transformer 架构"
slug: transformer-modern-llm
date: "2026-12-06T01:21:52+08:00"
draft: false
description: "沿仅解码器模型的一次前向传播，对照 Pre-Norm、RMSNorm、RoPE、SwiGLU 和稀疏专家路由。"
categories:
    - 深度学习
tags:
    - Transformer
    - 大语言模型
    - PyTorch
---

[Transformer 解码器](/p/transformer-decoder/)一篇已经把因果自注意力和前馈网络接成了仅解码器模型。现代 LLM 可以沿用这条数据路径，再改变归一化的位置、位置表示的方式以及前馈层的内部结构。本篇用同一个小块分别接入稠密和稀疏前馈层，说明每项变更出现在何处、解决什么问题以及会带来哪些代价。LLaMA 和 Mixtral 分别作为稠密架构与稀疏架构的案例。[LLaMA](https://arxiv.org/html/2302.13971#S2.SS2) · [Mixtral](https://arxiv.org/html/2401.04088#S2)

## 一、沿一个 Pre-Norm 块走一次前向

给定输入表示 \(X\)，每个块先让词元之间交换信息，再对每个位置独立变换特征。两组子层分别执行一次预归一化和残差相加。

\[
U=X+\operatorname{Attn}\bigl(\operatorname{RMSNorm}_1(X)\bigr)
\]

\[
Z=U+\operatorname{FFN}\bigl(\operatorname{RMSNorm}_2(U)\bigr)
\]

![块中有两个预归一化残差子层，第一组为带 RoPE 的因果注意力，第二组为稠密或专家前馈层](modern-block.svg)

图中的两条绿色路径都从输入直接连到加法节点。Pre-Norm 的归一化只发生在变换支路，累加后的残差流本身可以保留不同的幅度。RMSNorm 沿每个词元的特征维计算均方根，再进行按特征缩放。相较 LayerNorm，它少做一步中心化，因而不能消去一个加到所有特征上的常量偏移。选用 Pre-Norm 和选用 RMSNorm 是两项不同的决策，前者决定放在哪里，后者决定怎样归一化。[RMSNorm](https://arxiv.org/abs/1910.07467) · [归一化位置的研究](https://proceedings.mlr.press/v119/xiong20b.html)

LLaMA 对注意力与前馈子层的输入分别做 RMSNorm，并用 RoPE 提供位置。对照[基本组件篇](/p/transformer-components/)的二维旋转，这里的变化发生在每层的查询、键投影之后。值向量直接用于加权汇总。RoPE 让同一分量对的点积带有关联位置的相对位移，因果掩码则控制查询能访问哪些键。它们在注意力里承担不同的工作。[LLaMA 架构](https://arxiv.org/html/2302.13971#S2.SS2) · [RoFormer](https://arxiv.org/abs/2104.09864)

~~~python
class ModernBlock(nn.Module):
    def __init__(self, ffn):
        super().__init__()
        self.attention_norm = nn.RMSNorm(WIDTH, eps=1e-5)
        self.attention = RotaryAttention()
        self.ffn_norm = nn.RMSNorm(WIDTH, eps=1e-5)
        self.ffn = ffn

    def forward(self, x):
        x = x + self.attention(self.attention_norm(x))
        return x + self.ffn(self.ffn_norm(x))
~~~

## 二、SwiGLU 怎样放进前馈层

原版前馈层先升维，经 ReLU 后再降回模型宽度。SwiGLU 的前馈层改为两条并行的升维投影。一条生成门控向量，另一条生成内容向量。对单个位置的行向量 \(x\)，采用行向量乘矩阵的约定。

\[
g=\operatorname{SiLU}(xW_{\mathrm{gate}}),
\qquad
u=xW_{\mathrm{up}},
\qquad
\operatorname{FFN}(x)=(g\odot u)W_{\mathrm{down}}
\]

![SwiGLU 的门控支路先投影再过 SiLU，内容支路只投影，两个结果逐元素相乘后再降维](swiglu-branches.svg)

门控和内容来自同一个位置，输出仍对应这个位置。图中相乘的两个向量等宽，再由降维投影回模型宽度 \(d\)。这样每个位置的中间特征可以按输入得到不同的缩放。SiLU 的输出可以大于 \(1\)，也可以是负值，门控因而能放大特征或改变其符号。

多一条升维投影也增加了参数和中间激活。同样使用内部宽度 \(h\) 且忽略偏置时，普通两层前馈网络有 \(2dh\) 个参数，SwiGLU 有 \(3dh\) 个。若希望维持大致相同的权重预算，可以把 SwiGLU 的内部宽度设为原来的约 \(2/3\)。本实验取 \(d=24\)，普通前馈层的比较宽度为 \(48\)，SwiGLU 宽度为 \(32\)，两者均为 \(2304\) 个权重。在这个预算下，换来门控的同时减少了内部通道数。[LLaMA 架构](https://arxiv.org/html/2302.13971#S2.SS2)

~~~python
class SwiGLU(nn.Module):
    def __init__(self):
        super().__init__()
        self.gate = nn.Linear(WIDTH, HIDDEN, bias=False)
        self.up = nn.Linear(WIDTH, HIDDEN, bias=False)
        self.down = nn.Linear(HIDDEN, WIDTH, bias=False)

    def forward(self, x):
        return self.down(nn.functional.silu(self.gate(x)) * self.up(x))
~~~

## 三、从一个前馈网络到稀疏专家

稠密块让所有词元使用同一个前馈网络。稀疏 MoE 把这个位置换成一组专家和一个路由器。路由器看当前位置的表示，为每个专家打分，选出得分最高的 \(k\) 个，对这些分数做 softmax，再按权重合并所选专家的输出。[Mixtral](https://arxiv.org/html/2401.04088#S2.SS1)

### 3.1 手算一个词元的路由

设四个专家的路由 logits 为 \((\ln 3,\ln 2,\ln 4,0)\)，按零开始编号。取 Top-2 会选中专家 \(2\) 和 \(0\)，两者归一化后的权重分别为 \(4/7\) 和 \(3/7\)。若专家输出分别是 \((2,4)\) 和 \((1,0)\)，合并后的输出为

\[
\frac{4}{7}(2,4)+\frac{3}{7}(1,0)
=\left(\frac{11}{7},\frac{16}{7}\right)
\]

![一个词元选择专家 2 与 0，以 4/7 和 3/7 对它们的输出加权求和](moe-routing.svg)

脚本对每个专家收集路由到它的词元，在同一专家内批量执行 SwiGLU。一个词元可以出现在多个专家的输入中，计算完再把各自加权结果累加回原位置。

### 3.2 区分总权重与每词元所用权重

假设有 \(E\) 个等宽专家，每个专家有 \(P\) 个权重，路由器有 \(R\) 个权重。只统计前馈与路由部分，参数量和单个词元使用的权重数分别为

\[
P_{\mathrm{total}}=EP+R,
\qquad
P_{\mathrm{active}}=kP+R
\]

| 本文的前馈配置 | 总权重 | 每词元使用的权重 |
| --- | ---: | ---: |
| 一个稠密 SwiGLU | 2304 | 2304 |
| 四个等宽专家，Top-2 | 9312 | 4704 |

这个小对照里，Top-2 比让同一词元运行全部四个专家少用两个专家，但每词元用的权重仍多于表中的单个稠密前馈层。MoE 的价值在于总容量和单词元计算量可以分别控制。模型仍需存储全部专家权重，路由也可能让某些专家收到更多词元。专家分布到不同设备时，还会增加词元分派和结果汇合的通信。真实运行时间受算子、负载和设备布置影响，权重计数只反映这里的结构差别。[Mixtral](https://arxiv.org/html/2401.04088#S2.SS1)

## 四、用 PyTorch 核对结构

下载 [modern.py](modern.py)。脚本构造同宽的两个因果解码器块，前馈层分别选用 SwiGLU 和 MoE。它核对每词元的专家输出与逐个调用后手工加权一致，核对前馈权重计数，并固定前缀、只替换后缀，验证两种块的前缀输出都保持一致。这个实验观察结构和数值路径，不评估训练质量或推理速度。

~~~bash
python modern.py
~~~

运行环境为 Apple Silicon Mac，Python 3.12.16、PyTorch 2.15.0 和 Matplotlib 3.11.2。脚本生成本文的三张图。
