---
title: "深度学习（三）：Transformer 的基本组件"
slug: transformer-components
date: "2026-12-06T01:21:49+08:00"
draft: false
description: "从 BPE 分词与嵌入出发，推导自注意力、RoPE、残差连接与归一化，并说明分类词元怎样汇聚信息。"
categories:
    - 深度学习
tags:
    - Transformer
    - NumPy
---

Transformer 处理的是一串向量。文本如何变成这些向量？一个位置又怎样根据内容选择要读取的其他位置？本文从 BPE 分词和嵌入开始，用三个词元手算自注意力，再讨论序列中的位置、可见范围和汇聚方式。最后推导残差连接与归一化如何影响深层网络中的信号和梯度。

## 一、从文本到输入矩阵

### 1.1 定义

**分词器（tokenizer）**接收一段文本，按切分规则得到有序词元，再用词表映射 \(v\) 将每个词元转换成整数编号。若词表大小为 \(\lvert\mathcal V\rvert\)，输出就是一个长度为 \(T\) 的整数序列，每项在 \(0\) 到 \(\lvert\mathcal V\rvert-1\) 之间。这里的 \(T\) 是切分后得到的词元数。嵌入查表接收这个编号序列和矩阵 \(E\in\mathbb R^{\lvert\mathcal V\rvert\times d_{\mathrm{model}}}\)，输出 \(X\in\mathbb R^{T\times d_{\mathrm{model}}}\)。\(X\) 的第 \(i\) 行是编号 \(v(t_i)\) 在 \(E\) 中对应的行，\(t_i\) 是第 \(i\) 个词元。

常见方法的区别在于切分规则。

| 方法 | 怎样决定切分位置 | 主要取舍 |
| --- | --- | --- |
| 按词切分 | 用空格、词典或语言特定的边界规则取得整词。 | 一个常见词只占一个位置。固定词表难以覆盖所有词形和生僻词。 |
| 按字符或字节切分 | 每个字符或编码后的每个字节直接成为一个单位。 | 基础词表可以很小，同一段文本通常会得到更长的序列。 |
| BPE | 训练时反复合并最常见的相邻符号对，编码时复用合并规则的顺序。 | 常见片段用较少的词元表示，罕见片段保留较细的切分。切分会受语料频次影响。[子词 BPE](https://aclanthology.org/P16-1162/) |
| WordPiece | 以 BERT 使用的编码方式为例，从当前位置找词表中能够匹配的最长片段，再继续处理剩余部分。 | 每一步只做局部选择。无法完整覆盖一个词时，BERT 的实现会返回未知词元。[Fast WordPiece Tokenization](https://aclanthology.org/2021.emnlp-main.160/) |
| Unigram | 给每个子词一个概率，用各子词概率的乘积给整种切分打分。确定性编码选得分最高的切分。 | 可以在同一词表下比较或抽样不同的切分。[Unigram 子词模型](https://aclanthology.org/P18-1007/) |

本节选 BPE，因为从少量基本符号出发，只增加两条规则就能手算词表和编码结果。它在词表容量与编码长度之间提供了一个可调的取舍。训练语料变了，学出的合并顺序也可能变化。若实现将全部 UTF-8 字节都放进基础词表，未见字符仍可按字节编码。

**BPE（Byte Pair Encoding，字节对编码）**接收训练语料、基本符号和合并次数上限，输出词表和有序合并规则。每条规则形如 \((a,b)\mapsto ab\)，其中 \(a,b\) 是已经存在的符号。编码阶段接收新文本和训练所得的规则，输出合并后的词元序列。本文采用字符级的简化版本，假设空白是词的边界，只允许词内合并，忽略词尾标记。有多个频次并列的相邻对时，示例代码用符号对的字典序决定选择。若出现词表不能覆盖的字符，这个版本在编号查找时会报错。

### 1.2 推导

**第一步，统计候选对。** 设某轮处理一个长为 \(m\) 的符号序列 \(s=(s_0,\ldots,s_{m-1})\)，这个序列在语料中出现 \(f\) 次。每个起点 \(i\) 只检查一次左右相邻的两个符号，该序列对候选 \((a,b)\) 的频次贡献为

\[
f\sum_{i=0}^{m-2}\mathbf 1\{(s_i,s_{i+1})=(a,b)\}
\]

将所有词的贡献相加得到本轮频次。不同起点可以共享一个位置，长度不足二的序列贡献零。这里按词统计。如果实现允许跨空格合并，就需要改变序列边界再统计。

**第二步，选定规则。** 本轮频次最高的对成为本轮的合并规则。

**第三步，执行合并。** 从左向右扫描，命中就消费两个旧符号并输出一个新符号，所以下次检查从 \(i+2\) 开始。未命中只消费一个，从 \(i+1\) 继续。这来自同一个输入位置只能出现在一个输出词元中的约束。计数遍历所有起点，实际合并每次最多消费两个位置。用更新后的序列重新统计，直到达到轮数上限或没有相邻对。[子词 BPE，算法 1](https://aclanthology.org/P16-1162.pdf)

**第四步，编码。** 按学到的顺序，对新文本依次应用训练所得的规则。这个阶段使用已固定的规则优先级。

**第五步，查表。** 对最终的 \(t_0,\ldots,t_{T-1}\) 逐项取编号得到序列 `ids`。按照定义，\(X_{i,:}=E_{v(t_i),:}\)，所以一次索引即可得到所有行，写作 `X = E[ids]`。

### 1.3 例子

训练语料就下面这一行，共三个词，中间由空格隔开。这个例子按空格预切分，只统计每个词内部的相邻对。空格没有加入词表，也不参与合并。初始词表只有 `h` 和 `m`。

~~~text
hmmm hmmm hmm
~~~

**第一轮先统计，再合并。** 对一个 `hmmm`，把三个 `m` 按位置记成 `m₁ m₂ m₃`。从左到右滑动一个宽度为二的窗口，依次看到 `(h,m₁)`、`(m₁,m₂)` 和 `(m₂,m₃)`。后两对共享 `m₂`，但它们从不同位置开始，所以 `(m,m)` 计两次。

| 原词 | 出现次数 | 一个词内统计到的相邻对 |
| --- | ---: | --- |
| `hmmm` | 2 | `(h,m)` 一次，`(m,m)` 两次 |
| `hmm` | 1 | `(h,m)` 一次，`(m,m)` 一次 |

整行语料中，`(h,m)` 共 \(2\times1+1=3\) 次，`(m,m)` 共 \(2\times2+1=5\) 次。第一条规则因此是 `m + m → mm`。

执行合并时，从左到右替换**互不重叠**的相邻对。对 `h m₁ m₂ m₃` 来说，先把 `m₁ m₂` 合成一个词元 `mm`。`m₂` 已经包含在新词元里，最后的 `m₃` 保留。这里**统计到两对，实际只合并一次**。可对照原论文第 3.2 节的算法，统计遍历每对相邻位置，替换发生在另一步。[子词 BPE 的算法说明](https://aclanthology.org/P16-1162.pdf)

**第二轮用合并后的序列重新统计。** 下表中的分隔点表示词元边界，`mm` 已经是一个整体。

| 原词 | 第一轮后 | 两个相邻词元的累计次数 |
| --- | --- | --- |
| 两个 `hmmm` | 两个 `h · mm · m` | `(h,mm)` 两次，`(mm,m)` 两次 |
| 一个 `hmm` | 一个 `h · mm` | `(h,mm)` 一次 |

`(h,mm)` 共三次，`(mm,m)` 共两次。第二条规则是 `h + mm → hmm`。第二轮结束后，整行的三个词依次变成 `hmm · m`、`hmm · m`、`hmm`。给词表 `h, m, mm, hmm` 依次编号 \(0,1,2,3\)。

**编码新输入。** 对文本 `hmmmm h`，初始的两个符号序列分别是 `h · m · m · m · m` 和 `h`。先处理第一个词 `hmmmm`。规则一把四个 `m` 两两合并，得到 `h · mm · mm`。规则二把开头两项合并，得到 `hmm · mm`。空格后的独立字符 `h` 保持原样，因此整个输入的词元是 `hmm · mm · h`，编号为 `[3, 2, 0]`。

**查嵌入表。** 为手算指定 \(d_{\mathrm{model}}=2\) 和下列 \(E\)。沿用 `ids = [3, 2, 0]`，取 \(E\) 的第 \(3,2,0\) 行得到 \(X\)。本例的计数、编号与矩阵元素都是精确整数。

\[
E=\begin{pmatrix}1&1\\2&1\\0&1\\1&0\end{pmatrix},
\qquad
X=\begin{pmatrix}1&0\\0&1\\1&1\end{pmatrix}
\]

![上半图将 hmmmm h 切成 hmm、mm、h 并查词表得到编号 3、2、0。下半图按编号从 E 取第 3、2、0 行，依次放入 X](embedding-lookup.svg)

上半图在得到编号时结束，属于分词器。下半图属于模型的嵌入层。同色的行表示同一个向量在 \(E\) 和 \(X\) 中的位置。例如编号 \(3\) 在 \(E\) 中位于最后一行，在 \(X\) 中是第一行。

### 1.4 代码

下面的代码可以直接运行，依赖 Python 3.12.16 和 NumPy 2.5.5。两轮统计使用 `zip(word, word[1:])` 遍历所有起点，实际合并命中后执行 `i += 2`。程序依次打印语料、每轮词频与规则、编码的中间序列、编号和嵌入矩阵。输出中的数值都用整数，和手算值完全一致。

~~~python
from collections import Counter

import numpy as np


def merge_pair(symbols, pair):
    merged = []
    i = 0
    while i < len(symbols):
        if symbols[i:i + 2] == pair:
            merged.append("".join(pair))
            i += 2
        else:
            merged.append(symbols[i])
            i += 1
    return tuple(merged)


def train_bpe(corpus, steps):
    words = Counter(tuple(word) for word in corpus.split())
    print("初始序列及词频", dict(words))
    rules = []
    for round_id in range(1, steps + 1):
        pairs = Counter()
        for word, count in words.items():
            for pair in zip(word, word[1:]):
                pairs[pair] += count
        if not pairs:
            break
        pair = min(pairs, key=lambda p: (-pairs[p], p))
        rules.append(pair)
        print(f"第 {round_id} 轮计数", dict(pairs))
        print(f"第 {round_id} 轮规则", pair, "→", "".join(pair))
        updated = Counter()
        for word, count in words.items():
            updated[merge_pair(word, pair)] += count
        words = updated
        print(f"第 {round_id} 轮后", dict(words))
    return rules


def tokenization_demo():
    corpus = "hmmm hmmm hmm"
    print("语料", corpus)
    rules = train_bpe(corpus, steps=2)
    assert rules == [("m", "m"), ("h", "mm")]
    assert merge_pair(tuple("hmmm"), rules[0]) == ("h", "mm", "m")
    vocab = {token: i for i, token in enumerate(("h", "m", "mm", "hmm"))}
    print("词表", vocab)
    text = "hmmmm h"
    symbols = [tuple(word) for word in text.split()]
    print("编码输入", text, symbols)
    for round_id, pair in enumerate(rules, 1):
        symbols = [merge_pair(word, pair) for word in symbols]
        print(f"编码第 {round_id} 步", symbols)
    tokens = [token for word in symbols for token in word]
    ids = [vocab[token] for token in tokens]  # shape: (T,)；Python 列表
    assert ids == [3, 2, 0]
    print("编号", ids)
    E = np.array([[1, 1], [2, 1], [0, 1], [1, 0]])  # shape: (4, 2)
    X = E[ids]  # shape: (3, 2)
    print("E =\n", E, sep="")
    print("X =\n", X, sep="")
    return text, tokens, ids, E, X


tokenization_demo()
~~~

## 二、自注意力是基于内容的加权汇总

### 2.1 用 Q、K 打分，用 V 汇总

假设位置 \(i\) 要从序列中读取信息。它先根据自己的内容产生一个查询 \(q_i\)，并与候选位置的键 \(k_j\) 计算匹配分数。分数越大，那个位置提供的值 \(v_j\) 在加权和中的系数就越大。**Q 和 K 决定读哪里、读多少，V 决定读出的内容。**

这里的“相似度”指模型学到的匹配分数。点积既受方向影响，也受向量长度影响。查询和键又来自不同的参数投影，同一对位置交换查询和键的角色后，分数一般会变化。

对所有位置同时投影。本篇把投影权重写成右乘的形状，因此每一列对应一个输出分量。

\[
Q=XW_Q,\qquad K=XW_K,\qquad V=XW_V
\]

三路都由同一个 \(X\) 得到，这就是**自**注意力。\(Q\) 和 \(K\) 的每行宽度都是 \(d_k\)，才能做点积。\(V\) 的每行宽度 \(d_v\) 可以单独设定。写成矩阵形式，得到

\[
S=\frac{QK^\mathsf T}{\sqrt{d_k}},
\qquad P=\operatorname{softmax}_{\mathrm{row}}(S),
\qquad O=PV
\]

分数矩阵 \(S\) 的行是查询，列是候选键。沿行归一化后，\(P\) 的一行就是该查询在所有候选位置上的权重分布。\(O\) 的一行是对应的值向量加权和。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS1)

### 2.2 手算第二个位置的输出

沿用上节的 \(X\)，取 \(W_Q=W_K=I\)，令 \(W_V=\operatorname{diag}(2,1)\)。从零开始编号，位置 \(1\) 的查询是 \((0,1)\)，它和三个键 \((1,0),(0,1),(1,1)\) 的点积依次为 \(0,1,1\)。记 \(t=\exp(1/\sqrt 2)\)，缩放后归一化得到

\[
P_{1,:}=\frac{(1,t,t)}{1+2t}
\approx(0.1978,0.4011,0.4011)
\]

![第二个位置的查询与三个键匹配，得到的权重分别乘到三个对应的值向量上](attention-content.svg)

图中位置 \(1\) 和 \(2\) 的键给出相同的分数，所以权重相等。它们各自提供 \((0,1)\) 和 \((2,1)\) 两个不同的值，仍会向输出贡献不同的特征。三个贡献相加得到 \(O_{1,:}\approx(1.1978,0.8022)\)。

### 2.3 为什么除以 \(\sqrt{d_k}\)

先看不缩放的点积 \(q^\mathsf T k=\sum_{r=1}^{d_k}q_r k_r\)。作一个解释尺度的简化假设，查询与键的各分量相互独立，均值为零，方差为一。于是每个乘积 \(q_r k_r\) 的均值为零，二阶矩为 \(\mathbb E[q_r^2]\mathbb E[k_r^2]=1\)。各项独立，方差相加。

\[
\operatorname{Var}(q^\mathsf T k)=d_k,\qquad
\operatorname{Var}\left(\frac{q^\mathsf T k}{\sqrt{d_k}}\right)=1
\]

这里关键的是分数差的量级。点积宽度增加时，未缩放分数的标准差随 \(\sqrt{d_k}\) 增长，softmax 更容易把权重集中到少数位置。对两个候选分数 \(s_1,s_2\)，第一项的概率和对分数差的导数为

\[
p_1=\frac{1}{1+\exp(-(s_1-s_2))},\qquad
\frac{\partial p_1}{\partial(s_1-s_2)}=p_1(1-p_1)
\]

分数差为 \(1\) 时，导数约为 \(0.197\)。差为 \(8\) 时，概率已接近 \(1\)，导数约为 \(0.000335\)。在这种状态下，分数变化很难改变权重，梯度也较难沿注意力权重传回 Q、K。缩放的作用是控制打分的初始尺度。真实网络中的分量会随训练变化，注意力仍可能集中。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS1)

![两个分数的差逐渐增大时，较高分数对应的概率趋近一，局部导数趋近零](softmax-saturation.svg)

绿色曲线表示局部导数。图中分数差继续增大时，权重已经接近饱和，进一步提高分数对权重的影响很小。

### 2.4 多头如何并行匹配

一个头给每个查询一组位置权重。多头让几个头各自投影 Q、K、V，各算一份加权结果。可以把每个头理解成一种可以独立学习的匹配方式。它们最终学到什么，取决于训练数据和目标。

\[
H_i=\operatorname{Attention}(XW_Q^{(i)},XW_K^{(i)},XW_V^{(i)}),
\qquad O=\operatorname{Concat}(H_1,\ldots,H_h)W_O
\]

![同一个输入分别进入两个注意力头，各头有自己的 Q、K、V，输出沿特征轴拼接并投影回模型宽度](multi-head-attention.svg)

图中两条路径都保留 \(T\) 个位置。拼接增加的是每个位置的特征数，输出投影再把宽度变回 \(d_{\mathrm{model}}\)，以便与输入做残差相加。固定总宽度时，增加头数通常会减小每个头的宽度。每个全注意力头仍要为长度为 \(T\) 的序列形成 \(T\times T\) 个分数。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS2)

## 三、因果掩码决定哪些内容可以读取

语言模型预测下一个词元时，位置 \(i\) 只能读取截至 \(i\) 的输入。对第 \(i\) 行分数，在 softmax 之前将 \(j>i\) 的条目标为 \(-\infty\)。这些位置的指数权重为零，其余位置的权重仍会归一化到和为一。

沿用位置 \(1\) 的例子。屏蔽未来的键 \(2\) 后，权重从 \((1,t,t)/(1+2t)\) 改为 \((1,t,0)/(1+t)\)，输出从 \((1.1978,0.8022)\) 改为 \((0.6605,0.6698)\)。如果只在 softmax 后把第三项改成零，保留下来的权重之和会小于一。

![同一组三词元的注意力权重在有无因果掩码时的对照](causal-attention.svg)

右图第一行只能读位置 \(0\)，第二行能读前两个位置，最后一行可以读全部三个位置。掩码描述的是位置间的可见关系。编码器在处理已知的完整输入时可以使用双向注意力，后续两篇会把这两种布局分别组装起来。

## 四、让注意力感知位置

### 4.1 将绝对位置加到输入

只用词元嵌入且不加掩码时，无论怎样重排 \(X\) 的行，\(Q,K,V\) 都跟着重排，注意力的输出也只会作同样的重排。模型可以计算内容匹配，但无法仅凭这个运算辨别内容原来的顺序。

一种办法是在第一层之前使用 \(x_i=e_{\mathrm{token}}+e_{\mathrm{pos},i}\)。例如，同一个词元出现在位置 \(0\) 和 \(2\)，词元嵌入相同，分别加入两个位置向量后，送入投影的向量就能区分。位置向量可以学习，也可以用固定函数生成。可学习的位置表可以随训练调整，但超过表长的位置无法直接索引。原版 Transformer 用不同频率的正弦、余弦生成位置向量。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS5)

### 4.2 RoPE 如何让点积用上相对位置

RoPE 在计算分数前旋转查询和键。先看一个二维分量对。逆时针旋转角度 \(\alpha\) 的矩阵是

\[
R(\alpha)=
\begin{pmatrix}
\cos\alpha & -\sin\alpha\\
\sin\alpha & \cos\alpha
\end{pmatrix}
\]

在这个分量对上，令每前进一个位置就多旋转 \(\theta\)。位置 \(i\) 的查询旋转 \(i\theta\)，位置 \(j\) 的键旋转 \(j\theta\)。同时把两个旋转后的向量转回 \(i\theta\)，夹角不变，查询回到原方向，键剩下 \((j-i)\theta\) 的旋转。用矩阵写就是

\[
\begin{aligned}
(R(i\theta)q)^\mathsf T(R(j\theta)k)
&=q^\mathsf T R(-i\theta)R(j\theta)k\\
&=q^\mathsf T R((j-i)\theta)k
\end{aligned}
\]

![左图对查询和键分别施加位置旋转，右图将两者共同转回查询的角度，二者夹角保持相同](rope-relative-rotation.svg)

例如 \(q=k=(1,0)^\mathsf T\)，位置分别为 \(1,2\)，取 \(\theta=\pi/4\)。两个向量旋转后的夹角是 \(\pi/4\)，点积为 \(\sqrt 2/2\)。位置同时改成 \(3,4\)，点积仍相同。完整 RoPE 对不同的二维分量对使用不同频率，并在每层作用于 \(Q,K\)。值向量 \(V\) 仍负责提供内容，掩码仍决定可见范围。旋转公式能为新位置计算角度，实际外推效果仍要看训练和评估。[RoFormer](https://arxiv.org/abs/2104.09864)

## 五、用额外词元汇聚序列信息

分类任务最终需要一个整段输入的表示。有两种直接的做法。可以对有效位置做平均池化，也可以添加一个专门读取上下文的位置。BERT 在序列开头放入特殊词元 `[CLS]`，把它最后一层的表示交给分类头。[BERT 原论文](https://arxiv.org/abs/1810.04805)

![在序列前加入 CLS 词元，经过双向编码器后取 CLS 对应的输出行做分类](cls-readout.svg)

进入网络时，`[CLS]` 只是一个可学习的嵌入。进入自注意力后，它和普通词元一样会生成 Q、K、V。它的查询可以读其他位置的值，分类损失通过这个输出位置回传，模型由此学会为任务汇聚信息。实际读出使用的是最终的上下文表示。平均池化省去额外位置，给有效词元相同的显式汇聚权重。分类词元多占一个位置，也为任务保留了一条可以学习的读出路径。

这个思想还可以用多个任务向量。例如 DETR 使用一组可学习的对象查询，在解码器中从图像特征读取内容，产生一组检测结果。它与 `[CLS]` 共享“用可学习向量作为读出位置”的思想，读取内容时使用的是交叉注意力。严格因果模型中，前置读出词元无法访问后面的内容。若要汇聚整个前缀，可以在内容之后读出。[DETR 原论文](https://arxiv.org/abs/2005.12872)

## 六、残差连接怎样影响梯度

### 6.1 没有恒等支路时，梯度会逐层相乘

设各层为 \(x_{\ell+1}=F_\ell(x_\ell)\)。沿用[神经网络与激活函数](/p/ml-neural-networks/)的分母布局，令 \(D_\ell=\partial F_\ell/\partial x_\ell\)，并记 \(g_\ell=\nabla_{x_\ell}L\)。链式法则给出

\[
g_\ell=D_\ell g_{\ell+1},\qquad
g_0=D_0D_1\cdots D_{n-1}g_n
\]

只要每一层在相关方向上的梯度都收缩，就会出现连乘衰减。例如标量网络每层导数为 \(0.5\)，经过 \(20\) 层后梯度只剩 \(0.5^{20}\)，约为 \(9.54\times10^{-7}\)。

### 6.2 恒等支路把上游梯度直接传回来

加入残差后，层的更新变成 \(x_{\ell+1}=x_\ell+F_\ell(x_\ell)\)，对应微分和反向传播为

\[
dx_{\ell+1}=dx_\ell+dF_\ell(x_\ell),\qquad
g_\ell=(I+D_\ell)g_{\ell+1}
=g_{\ell+1}+D_\ell g_{\ell+1}
\]

第一项是恒等支路，把上游梯度直接传回。把各层的前向更新相加，也能得到 \(x_n=x_0+\sum_{\ell=0}^{n-1}F_\ell(x_\ell)\)。对这个式子求导，\(x_0\) 到 \(x_n\) 包含一条不经过各层变换的直接路径。变换支路导数小时，层的总导数接近恒等。例如标量残差支路每层导数为 \(-0.01\)，总导数就是 \(0.99\)，经过 \(20\) 层仍约为 \(0.818\)。

![普通层与小残差更新的标量梯度连乘，纵轴取对数尺度](residual-gradients.svg)

图中的两条曲线分别对应上面的两个标量例子，纵轴为对数尺度。恒等项提供梯度路径，其他路径仍会与它相加。如果变换项抵消恒等项，例如标量 \(F_\ell'(x)=-1\)，总导数仍可能为零。残差连接的作用是缓解梯度消失，它对任意权重没有下界保证。相加还要求两路形状一致，所以注意力与前馈子层最后都投影回模型宽度。[残差网络中的恒等映射](https://arxiv.org/abs/1603.05027)

## 七、归一化控制统计尺度

### 7.1 先看不归一化时的尺度变化

为看清尺度，考虑一组特征都被乘以 \(a\)，其方差从 \(\sigma^2\) 变成 \(a^2\sigma^2\)。若同样的放大反复发生，方差随层数按 \(a^{2n}\) 变化。实际网络每层会混合和更新特征，但这个例子解释了为什么特征尺度可能累积到不利于下一层计算的范围。例如过大的注意力分数差会让 softmax 更容易饱和。

对选定的一组特征，记均值为 \(\mu\)，方差为 \(\sigma^2\)。将中心化后的特征写成 \(u=(x-\mu)/\sqrt{\sigma^2+\varepsilon}\)，则

\[
\operatorname{mean}(u)=0,\qquad
\operatorname{mean}(u^2)=\frac{\sigma^2}{\sigma^2+\varepsilon}
\]

当方差远大于稳定项时，归一化后的二阶矩接近一。后续还可以用学习得到的缩放与平移调节分量，因此这是控制进入下一步的尺度的方式。它和残差的恒等梯度路径是两种不同的机制。

### 7.2 BatchNorm、LayerNorm 和 RMSNorm

以下都用同一个三行两列的矩阵比较，暂时省略可学习的仿射参数 \( \gamma,\beta\)。BatchNorm 的图中每行代表一个样本，LayerNorm 与 RMSNorm 的图中每行代表一个需要独立处理的向量。

| 方法 | 统计范围 | 基本操作 |
| --- | --- | --- |
| BatchNorm | 固定特征列，跨批次样本统计 | 减去该特征的均值，除以 \(\sqrt{\sigma^2+\varepsilon}\) |
| LayerNorm | 固定一个向量，沿它的特征维统计 | 减去该向量的均值，除以 \(\sqrt{\sigma^2+\varepsilon}\) |
| RMSNorm | 固定一个向量，沿它的特征维统计 | 用原始特征除以 \(\sqrt{\operatorname{mean}(x^2)+\varepsilon}\) |

![三个面板分别框出 BatchNorm 的一列以及 LayerNorm、RMSNorm 的同一行，展示统计范围](normalization-axes.svg)

第一行 \((1,3)\) 在 LayerNorm 下约变为 \((-1,1)\)，在 RMSNorm 下约变为 \((0.4472,1.3416)\)。LayerNorm 先减去行均值 \(2\)，RMSNorm 则保留两个分量的符号，再统一调整长度。只改变其他两行，这两种结果保持一致。BatchNorm 的统计值来自同列的多行，因此训练时会受到同批其他样本的影响。批次较小时统计量可能波动。推理时通常改用训练期间累计的统计量。Transformer 中常按每个词元自己的特征做 LayerNorm 或 RMSNorm，使这一步能独立处理每个位置。[BatchNorm](https://proceedings.mlr.press/v37/ioffe15.html) · [LayerNorm](https://arxiv.org/abs/1607.06450)

### 7.3 为什么 RMSNorm 只用二阶矩

未中心化的二阶矩包含两部分，\(\operatorname{mean}(x^2)=\sigma^2+\mu^2\)。RMSNorm 用它来控制向量的整体幅度。忽略 \(\varepsilon\) 和学习到的缩放，将所有分量同时乘正数 \(a\)，分子和分母都会乘 \(a\)，归一化后的结果相同。给所有分量加同一个常量时，结果一般会改变。举例来说，\((1,3)\) 和 \((3,5)\) 经 LayerNorm 都接近 \((-1,1)\)，经 RMSNorm 会得到不同方向的向量。

实际优势在于只计算均方这一项统计，省去中心化及其均值统计，同时保留对整体偏移的敏感性。是否值得保留偏移、能够节省多少运行时间，取决于模型和算子实现。RMSNorm 通常还带有学习到的逐特征缩放 \(\gamma\)。[RMSNorm 原论文](https://arxiv.org/abs/1910.07467)

### 7.4 归一化放在哪里

Post-Norm 先相加再归一化，Pre-Norm 先归一化变换支路的输入，再和原输入相加。

\[
y_{\mathrm{post}}=\operatorname{Norm}(x+F(x)),
\qquad
y_{\mathrm{pre}}=x+F(\operatorname{Norm}(x))
\]

![Pre-Norm 将归一化放在变换支路，Post-Norm 将它放在残差加法之后](residual-norm-placement.svg)

看绿色的恒等支路。Pre-Norm 的加法之后没有这一层的归一化，因而保留 6.2 所推导的直接梯度项。Post-Norm 约束的是加法后的整个输出，反向传播到两条支路之前都要先经过归一化。原版 Transformer 使用 Post-Norm。后续架构篇会用 Pre-Norm 对照这一位置选择。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS1) · [归一化位置的研究](https://proceedings.mlr.press/v119/xiong20b.html)

## 八、NumPy 复现

下载 [components.py](components.py) 并运行。脚本核对 BPE 合并规则、注意力权重、因果掩码、RoPE 点积和三种归一化，并生成正文的十张图。运行环境为 Apple Silicon Mac，Python 3.12.16、NumPy 2.5.5 和 Matplotlib 3.11.2。

~~~bash
python components.py
~~~

代码里的掩码用 `True` 表示可见，每行至少保留一个键。用于数值稳定的处理是在应用掩码后沿行减去最大分数，再取指数和归一化。逐行减最大值不会改变数学上的概率，具体实现也可以对照[神经网络与激活函数中的 softmax](/p/ml-neural-networks/#432-numpy-实现中的数值稳定性)。

~~~python
def softmax(scores):
    shifted = scores - scores.max(axis=-1, keepdims=True)
    unnormalized = np.exp(shifted)
    return unnormalized / unnormalized.sum(axis=-1, keepdims=True)


def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores)
    return weights, weights @ v
~~~

下一篇把这些部件组装成[Transformer 编码器](/p/transformer-encoder/)，用一个分类问题观察同一位置怎样读取左右两侧的信息。
