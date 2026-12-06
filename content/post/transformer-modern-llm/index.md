---
title: "深度学习（六）：现代 LLM 的 Transformer 架构"
slug: transformer-modern-llm
date: "2026-12-06T01:21:52+08:00"
draft: false
description: "沿仅解码器块推导 Pre-Norm 和 SwiGLU，再手算 MoE 的专家分派、输出聚合、路由梯度与负载均衡。"
categories:
    - 深度学习
tags:
    - Transformer
    - 大语言模型
    - PyTorch
---

[Transformer 解码器](/p/transformer-decoder/)一篇已经把因果自注意力和前馈网络接成了仅解码器模型。现代 LLM 可以沿用这条数据路径，再改变归一化的位置、位置表示的方式以及前馈层的内部结构。本篇用同一个小块分别接入稠密和稀疏前馈层，说明每项变更出现在何处、解决什么问题以及会带来哪些代价。LLaMA 和 Mixtral 分别作为稠密架构与稀疏架构的案例。[LLaMA](https://arxiv.org/html/2302.13971#S2.SS2) · [Mixtral](https://arxiv.org/html/2401.04088#S2)

## 一、沿一个 Pre-Norm 块走一次前向

给定 \(X\in\mathbb R^{B\times T\times d}\)，每个块先沿序列维交换信息，再沿特征维独立变换每个位置。两组子层各做一次预归一化和残差相加，产生的 \(U,Z\) 都与 \(X\) 同形。用 MoE 替换前馈分支时，仍按词元独立计算，输出形状也保持 \((B,T,d)\)，可以直接加回 \(U\)。

\[
U=X+\operatorname{Attn}\bigl(\operatorname{RMSNorm}_1(X)\bigr)
\]

\[
Z=U+\operatorname{FFN}\bigl(\operatorname{RMSNorm}_2(U)\bigr)
\]

![块中有两个预归一化残差子层，第一组为带 RoPE 的因果注意力，第二组为稠密或专家前馈层](modern-block.svg)

图中的两条绿色路径都从输入直接连到加法节点。Pre-Norm 的归一化只发生在变换支路，累加后的残差流本身可以保留不同的幅度。RMSNorm 沿每个词元的特征维计算均方根，再进行按特征缩放。相较 LayerNorm，它少做一步中心化，因而不能消去一个加到所有特征上的常量偏移。选用 Pre-Norm 和选用 RMSNorm 是两项不同的决策，前者决定放在哪里，后者决定怎样归一化。[RMSNorm](https://arxiv.org/abs/1910.07467) · [归一化位置的研究](https://proceedings.mlr.press/v119/xiong20b.html)

以脚本的 \((B,T,d)=(2,5,24)\) 为例。第一次 RMSNorm 在每个长度为 \(24\) 的向量上独立计算。Q、K、V 投影后均拆成 \(3\) 个宽度为 \(8\) 的头，形状是 \((2,3,5,8)\)。RoPE 在 Q、K 每个头内按位置旋转相邻分量，V 保持原值。因果注意力为每个头构造 \(5\times5\) 的可见关系，加权汇总 V 后拼回宽度 \(24\)，再经输出投影加回 \(X\)。第二次 RMSNorm 作用在 \(U\)，随后前馈网络独立处理每一行。LLaMA 采用了这套预归一化位置和位置表示。堆叠末尾的归一化和词表投影发生在图示的单块之外。[LLaMA 架构](https://arxiv.org/html/2302.13971#S2.SS2) · [基本组件篇](/p/transformer-components/)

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

取一个宽度为 \(2\) 的位置，设 \(x=(2,-1)\)、\(W_{\mathrm{gate}}=W_{\mathrm{down}}=I_2\)，\(W_{\mathrm{up}}\) 交换两列。门控支路计算 \(\operatorname{SiLU}(2,-1)=(1.762,-0.2689)\)，内容支路得到 \(u=(-1,2)\)，逐元素乘积和降维后的输出都是 \((-1.762,-0.5379)\)。第二个通道由正值变为负值，这也是把 SwiGLU 的乘数理解为门控系数时需要留意的一点。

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

混合专家层（Mixture of Experts，MoE）把图中第二条变换支路里的单个前馈网络换成 \(E\) 个独立的前馈网络和一个路由器。给定归一化后的一个词元向量 \(x\in\mathbb R^{1\times d}\)，路由矩阵 \(W_R\in\mathbb R^{d\times E}\) 产生 \(r=xW_R\)。每个专家 \(F_e\) 都把 \(d\) 维输入映射回 \(d\) 维。本节采用 Mixtral 式的 Top-\(k\) 归一化。先选择得分最高的专家集合 \(S\)，再在集合内计算权重。

\[
w_e=\frac{\exp(r_e)}{\sum_{j\in S}\exp(r_j)},\quad e\in S,
\qquad
y=\sum_{e\in S}w_eF_e(x)
\]

未选中的专家权重为零，可以跳过这些专家的前向计算。路由在专家维上做选择，专家的输入仍是当前词元的表示，因此这一层保持逐位置计算。Mixtral 每层有八个专家，每个词元选择两个。[Mixtral](https://arxiv.org/html/2401.04088#S2.SS1)

### 3.1 手算一个词元的路由

设四个专家的路由 logits 为 \((\ln 3,\ln 2,\ln 4,0)\)，按零开始编号。取 Top-2 会选中专家 \(2\) 和 \(0\)，两者归一化后的权重分别为 \(4/7\) 和 \(3/7\)。若专家输出分别是 \((2,4)\) 和 \((1,0)\)，合并后的输出为

\[
\frac{4}{7}(2,4)+\frac{3}{7}(1,0)
=\left(\frac{11}{7},\frac{16}{7}\right)
\]

![一个词元选择专家 2 与 0，以 4/7 和 3/7 对它们的输出加权求和](moe-routing.svg)

### 3.2 一批词元怎样分派和汇合

把批次与位置展平成 \(N=BT\) 行。脚本的路由器先产生 \((N,E)\) 的分数矩阵，再得到形状均为 \((N,k)\) 的专家编号和权重。以三行词元为例，保留 3.1 的第一行分数。下表给出各行 logits 的指数值，用这些值可以直接手算选中专家的相对权重。

| 词元行号 | 四个专家的指数项 | 选中的专家 | 对应权重 |
| --- | --- | --- | --- |
| 0 | \((3,2,4,1)\) | \(2,0\) | \(4/7,3/7\) |
| 1 | \((4,2,3,1)\) | \(0,2\) | \(4/7,3/7\) |
| 2 | \((3,4,2,1)\) | \(1,0\) | \(4/7,3/7\) |

![三行词元各选两个专家，四个专家分别收到三、一、二、零条分派](moe-dispatch.svg)

专家 \(0\) 收集行 \(0,1,2\)，专家 \(1\) 只收集行 \(2\)，专家 \(2\) 收集行 \(0,1\)，专家 \(3\) 不执行。每个专家分别批量运行，随后乘上各次分派的权重，按原行号做累加。行 \(2\) 的输出就来自专家 \(1\) 与 \(0\) 的两笔贡献。循环内部的关键代码如下，`rows` 是词元行号，`slots` 是这次分派在该行的 Top-\(k\) 结果中的索引。

~~~python
rows, slots = torch.where(chosen == i)
if rows.numel():
    contribution = weights[rows, slots, None] * expert(tokens[rows])
    mixed.index_add_(0, rows, contribution)
~~~

### 3.3 总权重、活跃权重与负载

假设有 \(E\) 个等宽专家，每个专家有 \(P\) 个权重，路由器有 \(R\) 个权重。只统计前馈与路由部分，参数量和单个词元使用的权重数分别为

\[
P_{\mathrm{total}}=EP+R,
\qquad
P_{\mathrm{active}}=kP+R
\]

| 本文的前馈配置 | 总权重 | 每词元使用的权重 |
| --- | ---: | ---: |
| 一个稠密 SwiGLU | 2304 | 2304 |
| 两倍内部宽度的稠密 SwiGLU | 4608 | 4608 |
| 四个等宽专家，Top-2 | 9312 | 4704 |

与宽度加倍的稠密层比较，两个活跃专家合计有相同数量的前馈权重，MoE 每词元还用到 \(24\times4=96\) 个路由权重。总权重则包含全部四个专家，这就把存储预算和单词元前馈计算预算分开了。权重计数也无法从表中推出实际速度。上例共有 \(Nk=6\) 次分派，但负载是 \((3,1,2,0)\)。专家分布在不同设备上时，词元向量需要送往专家所在设备，结果再送回原位置。负载较重的设备可能延长整步等待时间，通信开销还取决于专家布置和传输实现。[Mixtral](https://arxiv.org/html/2401.04088#S2.SS1) · [GShard](https://arxiv.org/abs/2002.05202)

### 3.4 路由器如何获得训练信号

Top-\(k\) 的离散编号本身没有可用的普通导数。在没有跨越选择边界的局部区间里，先固定 \(S\) 和各专家输出。由 softmax 的导数，对选中分数 \(r_e\) 求导时，权重 \(w_e\) 的变化率为 \(w_e(1-w_e)\)，其他权重 \(w_j\) 的变化率为 \(-w_jw_e\)。代入加权和，得到

\[
\frac{\partial y}{\partial r_e}
=w_e\left(F_e(x)-\sum_{j\in S}w_jF_j(x)\right)
=w_e(F_e(x)-y).
\]

回到 3.1，专家 \(2\) 的分数增加时，输出前两个分量的局部变化率是 \((12/49,48/49)\)，约为 \((0.2449,0.9796)\)。任务梯度可以通过这样的变化传给路由器。对本节的集合内 softmax，若 \(k=1\)，唯一权重恒为 \(1\) 且 \(F_e(x)=y\)，这条路径的导数为零。Switch Transformer 的 Top-1 使用全体专家 softmax 后选中的那一个概率，它仍随路由分数变化。[Switch Transformers](https://www.jmlr.org/papers/v23/21-0998.html)

以 Switch 的 Top-1 负载均衡损失为例。用 \(f_e\) 表示实际分给专家 \(e\) 的词元比例，用 \(\bar p_e\) 表示全体专家 softmax 产生的概率在批次内的均值。辅助项为

\[
L_{\mathrm{bal}}=E\sum_e f_e\bar p_e
\]

实际参与训练时再乘一个系数，与主任务损失相加。梯度经过 \(\bar p_e\)，\(f_e\) 来自离散选择。例如四个专家均匀分派且平均概率均为 \(0.2500\) 时，\(L_{\mathrm{bal}}=1.000\)。若每行概率都是 \((0.7000,0.1000,0.1000,0.1000)\)，实际分派比例为 \((1,0,0,0)\)，辅助项升至 \(2.800\)。它给过载的专家施加概率侧的训练信号，单个批次仍可能分配不均。[Switch Transformers](https://www.jmlr.org/papers/v23/21-0998.html)

## 四、用 PyTorch 核对结构

下载 [modern.py](modern.py)。脚本打印 SwiGLU 手算、Top-\(k\) 编号与权重、专家负载和均衡损失。它还构造同宽的稠密与 MoE 解码器块，核对逐词元加权、前馈权重计数以及替换后缀时前缀输出是否保持原值。实验只核对结构与数值路径。

~~~bash
python modern.py
~~~

运行环境为 Apple Silicon Mac，Python 3.12.16、PyTorch 2.15.0 和 Matplotlib 3.11.2。脚本生成本文的四张图。
