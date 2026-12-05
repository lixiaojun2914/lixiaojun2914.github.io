---
title: "深度学习（三）：Transformer 的基本组件"
slug: transformer-components
date: "2026-12-06T01:21:49+08:00"
draft: false
description: "用三个词元走完嵌入、自注意力与因果掩码，再用同一组矩阵比较残差支路和归一化。"
categories:
    - 深度学习
tags:
    - Transformer
    - NumPy
---

一批词元进入 Transformer 后，首先各自对应一个向量。自注意力让每个位置根据当前内容从其他位置汇集信息，因果掩码限制它能读取哪些位置，位置表示则让计算感知各位置的顺序和距离。本篇用三个词元手算这些步骤，再讨论如何通过残差连接与归一化把变换接成更深的网络。

## 一、从词元编号到输入矩阵

分词器把文本转成词元编号。本篇直接采用编号序列 `[0, 2, 1]`，把分词留到语言模型的数据处理。编号只用来索引嵌入表。词元在序列中的位置由它所在的行决定。

设词表大小为 \(|\mathcal V|\)，模型宽度为 \(d_{\mathrm{model}}\)，则嵌入表 \(E\) 的形状为 \(|\mathcal V|\times d_{\mathrm{model}}\)。本例用三行两列的嵌入表，按编号依次取第 \(0,2,1\) 行。

\[
E=\begin{pmatrix}1&0\\1&1\\0&1\end{pmatrix},
\qquad
X=E[[0,2,1]]
=\begin{pmatrix}1&0\\0&1\\1&1\end{pmatrix}
\]

![词元编号 0、2、1 依次查找嵌入表的对应行，形成三行两列的输入矩阵](embedding-lookup.svg)

在代码中，单个样本的输入形状为 \((T,d_{\mathrm{model}})\)，一批长度相同的输入则是 \((B,T,d_{\mathrm{model}})\)。位置与行一一对应。两个位置若出现同一个编号，查表时就会取到同一个词元向量，位置表示会在后续计算中补充位置信息。

## 二、自注意力

### 2.1 查询、键和值

对输入矩阵 \(X\) 做三次线性投影，本例省略偏置。这里的投影矩阵直接写成右乘的形状，每一列对应一个输出分量。

\[
Q=XW_Q,\qquad K=XW_K,\qquad V=XW_V
\]

查询 \(Q\) 表示当前位置用于匹配的信息，键 \(K\) 表示各位置用于匹配的信息，值 \(V\) 则是各位置实际提供给输出的数据。自注意力的三组投影来自同一个输入 \(X\)。查询和键的宽度必须相同，记为 \(d_k\)。值的宽度可以另设，记为 \(d_v\)。

先用查询与键的点积计算分数，再对每行分数做 softmax。每行对应一个查询位置，每列对应一个键位置。将得到的权重乘以值矩阵，就得到各查询位置的输出。

\[
S=\frac{QK^\mathsf T}{\sqrt{d_k}},
\qquad
P=\operatorname{softmax}_{\mathrm{row}}(S),
\qquad
O=PV
\]

除以 \(\sqrt{d_k}\) 有一个尺度上的理由。如果把查询与键的各分量视为相互独立、均值为零、方差为一的随机变量，点积的方差是 \(d_k\)，缩放后方差为一。这个简化模型说明了为什么使用平方根作为缩放因子。实际网络中的分量会随训练变化，缩放也不会把所有实际分数强制变成固定方差。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS1)

### 2.2 手算一次注意力

取 \(W_Q=W_K=I\)，令 \(W_V=\operatorname{diag}(2,1)\)。这样 \(Q=K=X\)，而三行值向量分别为 \((2,0),(0,1),(2,1)\)。位置从零开始编号。位置 \(1\) 的查询是 \((0,1)\)，它与三个键的点积依次为 \(0,1,1\)。令 \(t=\exp(1/\sqrt 2)\)，该查询的权重为

\[
P_{1,:}=\frac{(1,t,t)}{1+2t}
\]

将三个值向量按这组权重相加，得到 \(O_{1,:}\approx(1.1978,0.8022)\)。位置 \(1\) 和 \(2\) 的键得到同样的权重，但它们提供的值不同。这说明了键和值为什么要分别定义。

### 2.3 多头注意力

单个头给每个查询生成一组权重。多头注意力给不同的头各自的查询、键和值投影，使同一位置可以用几组不同的权重读取上下文。各头的输出在特征维拼接，再经过一次输出投影回到 \(d_{\mathrm{model}}\)。这个输出宽度也使它可以和原输入做残差相加。

多头提供了几组并行的匹配方式。固定总宽度时，分给每个头的维数通常会随头数增加而减小。对长度为 \(T\) 的序列，每个全注意力头仍会形成 \(T\times T\) 的分数矩阵，头数的变化并不会改变这个关于序列长度的开销。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS2)

## 三、因果掩码与位置表示

### 3.1 因果掩码限制可见范围

在按顺序生成词元的模型里，位置 \(i\) 可以读取到当前位置为止的输入。对第 \(i\) 行分数，在 softmax 之前将列号 \(j>i\) 的条目设为 \(-\infty\)。它们取指数后为零，其余位置在可见范围内重新归一化。

继续看位置 \(1\)。它能读取位置 \(0\) 和 \(1\)，位置 \(2\) 的权重变为零。此时权重变为 \((1,t,0)/(1+t)\)，所以输出是 \((2/(1+t),t/(1+t))\approx(0.6605,0.6698)\)。

![左图为三个位置间未掩码的注意力权重，右图施加因果掩码后右上角权重为零](causal-attention.svg)

读图时先选一行，再沿列找该查询读取了哪些键。右图的第一行只分给位置 \(0\) 权重 \(1\)。第二行把全部权重分给位置 \(0\) 和 \(1\)，第三行仍可访问三个位置。逐行看权重比只看三角形的形状更容易核对代码。

### 3.2 从绝对位置向量到 RoPE

最直接的方法是在进入网络时，把第 \(i\) 个词元的嵌入与位置 \(i\) 的向量相加。用可学习的位置表时，实现与词元查表很接近。它可随训练适应任务，参数量随预留的最大位置数增加，超过表长的新位置也无法直接索引。原版 Transformer 用固定频率的正弦、余弦生成位置向量，同样在输入处和词元嵌入相加。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS5)

RoPE 把位置用在查询与键的点积上。只看一个二维分量对，记旋转矩阵为 \(R(\theta)\)。位置 \(i\) 的查询旋转 \(i\theta\)，位置 \(j\) 的键旋转 \(j\theta\)。

\[
(R(i\theta)q)^\mathsf T(R(j\theta)k)
=q^\mathsf T R((j-i)\theta)k
\]

等式来自 \(R(i\theta)^\mathsf T=R(-i\theta)\) 及同一平面里旋转角可相加的性质。两次旋转合并为相对位移 \(j-i\) 对应的旋转。完整做法是在多个分量对上分别使用频率。因果掩码依然在打分后决定哪些键可见，两项计算可以配合使用。[RoFormer](https://arxiv.org/abs/2104.09864)

![左图分别旋转查询和键，右图对两者减去查询的旋转角，向量的相对夹角保持相同](rope-relative-rotation.svg)

两图里的两个向量同时绕原点旋转，长度和夹角保持一致，因而点积也保持一致。

## 四、残差连接与归一化

### 4.1 残差支路

设一个子层的变换为 \(F\)。残差连接写成 \(y=x+F(x)\)，于是输入可以沿恒等支路直接到达加法节点，同时沿变换支路形成更新。加法要求两路形状匹配。因此，注意力和逐位置前馈网络的内部宽度可以不同，子层输出仍需要回到输入宽度。

对求导也可以分开看两条路径。由 \(dy=dx+dF(x)\)，输入梯度包含一项从加法节点直接传回的上游梯度，以及经过 \(F\) 的另一项。这个结构解释了为什么残差支路提供了直接的梯度路径。

### 4.2 三种归一化的统计范围

把一个小矩阵的每一行当作一个输入向量，每一列当作一个特征。三种方法的主要区别在于取哪些数来计算统计量，以及是否先减均值。对选中的一组数，记均值为 \(\mu\)、方差为 \(\sigma^2\)。先忽略可学习的缩放和平移，公式如下。

| 方法 | 在本例中统计哪些数 | 归一化 |
| --- | --- | --- |
| BatchNorm | 对每个特征，跨样本沿列统计。这里以二维批次作为例子。 | \((x-\mu)/\sqrt{\sigma^2+\varepsilon}\) |
| LayerNorm | 每个位置独立，沿该位置的特征统计。 | \((x-\mu)/\sqrt{\sigma^2+\varepsilon}\) |
| RMSNorm | 每个位置独立，沿特征计算均方。 | \(x/\sqrt{\operatorname{mean}(x^2)+\varepsilon}\) |

以 \(X=\bigl(\begin{smallmatrix}1&3\\2&5\\4&6\end{smallmatrix}\bigr)\) 为例，取 \(\varepsilon=10^{-5}\)，第一行的结果约为 \((-1.0690,-1.3363)\)、\((-1,1)\)、\((0.4472,1.3416)\)。只改后两行，训练态 BatchNorm 的第一行结果会变化，另外两种保持原值。实际的 BatchNorm 在推理时通常使用训练中记录的统计量，而 LayerNorm 和 RMSNorm 使用当前向量的特征统计。这也是在 Transformer 中把 BatchNorm 当作统计轴的对照、再重点讲后两者的原因。[BatchNorm](https://proceedings.mlr.press/v37/ioffe15.html) · [LayerNorm](https://arxiv.org/abs/1607.06450) · [RMSNorm](https://arxiv.org/abs/1910.07467)

### 4.3 归一化在残差加法的哪一边

Post-Norm 先把子层输出与输入相加，再归一化。Pre-Norm 先归一化变换支路的输入，走过子层后再与原输入相加。

\[
y_{\mathrm{post}}=\operatorname{Norm}(x+F(x)),
\qquad
y_{\mathrm{pre}}=x+F(\operatorname{Norm}(x))
\]

![Pre-Norm 的归一化位于变换支路，Post-Norm 的归一化位于两路相加之后](residual-norm-placement.svg)

图中绿色线从输入直达加法节点。对 Pre-Norm 而言，从输入到子层输出的恒等路径不会经过归一化。对 Post-Norm 而言，子层的整个输出都受归一化约束，直接梯度路径也要经过该归一化。这个位置差别会影响深层训练的梯度行为。原版 Transformer 采用 Post-Norm，后续讲现代 LLM 时再沿实际模型查看 Pre-Norm 的组合。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS1) · [On Layer Normalization in the Transformer Architecture](https://proceedings.mlr.press/v119/xiong20b.html)

## 五、NumPy 复现

下载 [components.py](components.py) 并在同一目录运行。脚本核对手算的权重和输出、三种归一化的统计范围、以及旋转后点积的等式，同时生成四张图。运行环境为 Apple Silicon Mac，Python 3.12.16、NumPy 2.5.5 和 Matplotlib 3.11.2。

~~~bash
python components.py
~~~

脚本中的注意力函数接收二维的 \(Q,K,V\) 和可选的布尔掩码。掩码用 `True` 标记可见位置，每行至少保留一个位置。实现先应用掩码，再沿每一行减去最大分数后取指数。这里逐行平移用于数值稳定，与[神经网络与激活函数](/p/ml-neural-networks/)中的 softmax 实现采用同一原理。

~~~python
def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    shifted = scores - scores.max(axis=-1, keepdims=True)
    unnormalized = np.exp(shifted)
    weights = unnormalized / unnormalized.sum(axis=-1, keepdims=True)
    return weights, weights @ v
~~~

下一篇将这些部件接成[编码器](/p/transformer-encoder/)，看一个位置怎样同时利用左右两侧的信息。
