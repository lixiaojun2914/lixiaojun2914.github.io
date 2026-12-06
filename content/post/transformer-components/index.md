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

### 1.3 示例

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

### 2.1 定义

给定输入 \(X\in\mathbb R^{T\times d_{\mathrm{model}}}\)，单头自注意力用三组线性投影得到 \(Q=XW_Q\)、\(K=XW_K\)、\(V=XW_V\)。\(Q,K\) 的形状都是 \(T\times d_k\)，\(V\) 的形状为 \(T\times d_v\)。同一个 \(X\) 提供查询、键和值。如果查询来自另一组输入，这一步是交叉注意力。

记 \(S=QK^\mathsf T/\sqrt{d_k}\)，沿每行做 softmax 得到 \(P\)。\(S,P\) 都有 \(T\) 行 \(T\) 列，行是查询位置，列是键位置。对有限分数，单行概率位于 \((0,1]\)，行和为一。输出 \(O=PV\) 的形状为 \(T\times d_v\)。

多头注意力用各头的投影参数分别计算 \(O^{(1)},\ldots,O^{(h)}\)，再将它们沿特征维拼接，右乘 \(W_O\in\mathbb R^{hd_v\times d_{\mathrm{model}}}\)。输出宽度回到 \(d_{\mathrm{model}}\)，才能与输入逐元素相加。头数增加会给模型更多组可学习的匹配方式，固定总宽度时每个头通常会更窄。全注意力仍要处理每头 \(T\times T\) 个分数。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2)

### 2.2 推导

**第一步，计算匹配分数。** 矩阵乘法的定义给出 \((QK^\mathsf T)_{ij}=q_i^\mathsf T k_j\)，所以一行就是同一个查询与所有键的打分。点积既受向量方向影响，也受长度影响。由于 Q 和 K 可以有不同的投影，交换两个位置的角色时分数不必相等。

**第二步，控制点积的尺度。** 为了推导缩放因子，假设 \(q,k\) 的所有分量相互独立，均值为零，方差为一。于是 \(q_rk_r\) 的均值为零，二阶矩由独立性分解为 \(\mathbb E[q_r^2]\mathbb E[k_r^2]=1\)。独立项的方差相加，得到

\[
\operatorname{Var}(q^\mathsf T k)=d_k,\qquad
\operatorname{Var}\left(\frac{q^\mathsf T k}{\sqrt{d_k}}\right)=1
\]

实际网络中的查询和键可能相关，分量方差也会随训练变化，所以这里推出的是简化假设下的尺度。对两个候选，设分数差为 \(\Delta=s_1-s_2\)，第一个候选的权重为 \(p=1/(1+\exp(-\Delta))\)。对 \(\Delta\) 求导得到 \(dp/d\Delta=p(1-p)\)。分数差增大时，\(p\) 接近一，导数接近零，注意力权重对分数变化更不敏感。缩放使这种饱和不那么容易由维度增大直接触发。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS1)

**第三步，汇总值向量。** 将矩阵乘积 \(PV\) 展开，得到 \(O_{i,:}=\sum_j P_{ij}V_{j,:}\)。Q、K 只参与权重计算，实际进入加权和的是 V。代码里的 `weights @ v` 正好一次计算所有查询的加权和。

### 2.3 示例

沿用第一节的 \(X\)，只跟踪位置 \(1\) 的输出。令 \(d_k=d_v=2\)，第一个头取 \(W_Q=W_K=I_2\)、\(W_V=\operatorname{diag}(2,1)\)。第二个头取 \(W_Q=-I_2\)、\(W_K=W_V=I_2\)。这个人为指定的例子让两个头使用同样的键，便于单独观察改变查询如何改变权重。

| 计算项 | 第一个头 | 第二个头 |
| --- | --- | --- |
| 查询 \(q_1\) | \((0,1)\) | \((0,-1)\) |
| 三个键 | \((1,0),(0,1),(1,1)\) | \((1,0),(0,1),(1,1)\) |
| 三个值 | \((2,0),(0,1),(2,1)\) | \((1,0),(0,1),(1,1)\) |
| 未缩放点积 | \((0,1,1)\) | \((0,-1,-1)\) |
| 缩放后的 \(S_{1,:}\) | \((0,0.7071,0.7071)\) | \((0,-0.7071,-0.7071)\) |
| 权重 \(P_{1,:}\) | \((0.1978,0.4011,0.4011)\) | \((0.5035,0.2483,0.2483)\) |
| 三个加权值 | \((0.3956,0),(0,0.4011),(0.8022,0.4011)\) | \((0.5035,0),(0,0.2483),(0.2483,0.2483)\) |
| 输出 \(O_{1,:}\) | \((1.198,0.8022)\) | \((0.7517,0.4965)\) |

![第一个头通过查询与键得到三项权重，再用它们加权三个值向量](attention-content.svg)

令 \(W_O=\begin{pmatrix}I_2\\I_2\end{pmatrix}\)，两个头的输出先拼接成 \((1.198,0.8022,0.7517,0.4965)\)，投影后得到 \((1.950,1.299)\)。本例的输出投影恰好相加了两头的同一特征，一般的 \(W_O\) 可以混合任意特征。所有计算保留全精度，表格才舍入到四位有效数字。

![两个头独立投影并读取内容，然后沿特征维拼接、投影](multi-head-attention.svg)

单独比较两项 softmax。取 \((s_1,s_2)=(1,0)\) 时，\(p=0.7311\)，导数为 \(0.1966\)。把第一项提高到 \(8\)，则 \(p=0.9997\)，导数降到 \(0.0003352\)。

![随分数差增大，第一项的权重趋近于一，而它对分数差的导数趋近于零](softmax-saturation.svg)

### 2.4 代码

环境为 Python 3.12.16、NumPy 2.5.5。softmax 的实现逐行减去最大分数再取指数。减常数同时缩放分子和分母，因此权重保持相同，并让每行至少有一项指数为一。这个数值处理与点积缩放承担不同的工作。

~~~python
import numpy as np


def softmax(scores):
    shifted = scores - scores.max(axis=-1, keepdims=True)  # shape: (查询数, 键数)
    unnormalized = np.exp(shifted)  # shape: 与 shifted 相同
    return unnormalized / unnormalized.sum(axis=-1, keepdims=True)


def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])  # shape: (查询数, 键数)
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores)  # shape: 与 scores 相同
    return scores, weights, weights @ v


def report(**values):
    for name, value in values.items():
        array = np.asarray(value)  # shape: 与输入相同，标量为 ()
        formatted = np.array2string(array, formatter={"float_kind": lambda x: f"{x:#.4g}"})
        print(f"{name} = {formatted}")


def attention_demo():
    X = np.array([[1., 0.], [0., 1.], [1., 1.]])  # shape: (3, 2)
    I = np.eye(2)  # shape: (2, 2)
    W_O = np.vstack((I, I))  # shape: (4, 2)
    outputs = []
    for W_Q, W_K, W_V in ((I, I, np.diag([2., 1.])), (-I, I, I)):  # each: (2, 2)
        Q, K, V = X @ W_Q, X @ W_K, X @ W_V  # each: (3, 2)
        S, P, O = attention(Q, K, V)  # shapes: (3, 3), (3, 3), (3, 2)
        weighted = P[1, :, None] * V  # shape: (3, 2)
        report(query=Q[1], keys=K, values=V, dot_products=Q[1] @ K.T,
               scores=S[1], weights=P[1], weighted=weighted, output=O[1])
        outputs.append(O[1])
    joined = np.concatenate(outputs)  # shape: (4,)
    report(concatenated=joined, projected=joined @ W_O)
    scores = np.array([[1., 0.], [8., 0.]])  # shape: (2, 2)
    p = softmax(scores)[:, 0]  # shape: (2,)
    report(winning_probability=p, derivative=p * (1 - p))


attention_demo()
~~~

## 三、因果掩码决定哪些内容可以读取

### 3.1 定义

因果掩码是一个 \(T\times T\) 的布尔矩阵 \(M\)。当 \(j\le i\) 时，\(M_{ij}\) 为真，表示查询 \(i\) 可读取键 \(j\)。屏蔽位置的分数替换为 \(-\infty\)，再沿行做 softmax。输出仍有 \(T\) 行。这里输入长度为 \(T\ge1\)，每一行至少保留当前位置。如果合并其他掩码后整行不可见，这种直接用 \(-\infty\) 的归一化需要另行处理。

### 3.2 推导

固定查询 \(i\)。指数函数在分数趋向 \(-\infty\) 时趋于零。因此，被屏蔽的项同时从 softmax 的分子和归一化分母中消失。可见位置的权重变成

\[
P_{ij}=\frac{\exp(S_{ij})}{\sum_{k=0}^{i}\exp(S_{ik})},
\qquad j\le i
\]

对 \(j>i\)，权重是零，所以 \(O_{i,:}\) 只汇总前 \(i+1\) 个值。若在 softmax 后才把未来权重置零，保留项的权重和一般小于一。这就是代码先执行 `np.where(mask, scores, -np.inf)`，再调用 softmax 的原因。

### 3.3 示例

复用第二节第一个头的 \(Q,K,V\)。三个位置的掩码是

\[
M=\begin{pmatrix}1&0&0\\1&1&0\\1&1&1\end{pmatrix}
\]

对位置 \(1\)，分数从 \((0,0.7071,0.7071)\) 改成 \((0,0.7071,-\infty)\)。权重为 \((0.3302,0.6698,0)\)，对应的加权值为 \((0.6605,0),(0,0.6698),(0,0)\)，相加得到 \((0.6605,0.6698)\)。

![有无因果掩码时的注意力权重对照。右图的严格上三角为零](causal-attention.svg)

右图每行的可见范围逐步扩大。掩码禁止未来内容流入该位置，它本身没有为可见位置指定要分配多少权重。

### 3.4 代码

环境为 Python 3.12.16、NumPy 2.5.5。图中用两位小数标注权重，下面代码按四位有效数字输出。正文和代码的加权结果都先以完整精度求和再舍入。

~~~python
import numpy as np


def softmax(scores):
    shifted = scores - scores.max(axis=-1, keepdims=True)  # shape: (查询数, 键数)
    unnormalized = np.exp(shifted)  # shape: 与 shifted 相同
    return unnormalized / unnormalized.sum(axis=-1, keepdims=True)


def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])  # shape: (查询数, 键数)
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores)  # shape: 与 scores 相同
    return scores, weights, weights @ v


def report(**values):
    for name, value in values.items():
        array = np.asarray(value)  # shape: 与输入相同，标量为 ()
        formatted = np.array2string(array, formatter={"float_kind": lambda x: f"{x:#.4g}"})
        print(f"{name} = {formatted}")


def mask_demo():
    Q = np.array([[1., 0.], [0., 1.], [1., 1.]])  # shape: (3, 2)
    K = Q.copy()  # shape: (3, 2)
    V = np.array([[2., 0.], [0., 1.], [2., 1.]])  # shape: (3, 2)
    M = np.tril(np.ones((3, 3), dtype=bool))  # shape: (3, 3)
    S, P, O = attention(Q, K, V, M)  # shapes: (3, 3), (3, 3), (3, 2)
    report(mask=M, scores=S[1], weights=P[1], weighted=P[1, :, None] * V, output=O[1])


mask_demo()
~~~

## 四、让注意力感知位置

### 4.1 定义

**绝对位置嵌入**为每个位置 \(i\) 提供一个宽度为 \(d_{\mathrm{model}}\) 的向量 \(A_i\)，将词元嵌入 \(e_i\) 改为 \(e_i+A_i\)。输入序列的行数和宽度保持一致。若通过有限的可学习表查找 \(A_i\)，位置范围由表长决定。原版 Transformer 使用固定的正弦和余弦生成位置向量。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS5)

**RoPE** 对查询和键的每一对分量做旋转。以一个二维分量对为例，\(q,k\in\mathbb R^2\) 是列向量，在位置 \(i,j\) 分别输出 \(R(i\theta)q,R(j\theta)k\)，输出形状仍然是二维向量。旋转按分量对定义，因此对整个头使用这个写法时，参加旋转的特征数须为偶数。值向量 \(V\) 仍直接提供内容，可见范围仍由掩码决定。[RoFormer](https://arxiv.org/abs/2104.09864)

### 4.2 推导

没有掩码且没有位置表示时，一起重排输入的行会同样重排 \(Q,K,V\)。分数矩阵的行和列随之重排，最后输出也做同样的行重排。加入绝对位置向量后，同一个词元在不同位置送入投影的是不同的和，因此位置可以进入匹配分数。

RoPE 从二维旋转矩阵出发。逆时针旋转角为 \(\alpha\) 时，

\[
R(\alpha)=
\begin{pmatrix}
\cos\alpha & -\sin\alpha\\
\sin\alpha & \cos\alpha
\end{pmatrix}
\]

由旋转矩阵的正交性，\(R(i\theta)^\mathsf T=R(-i\theta)\)。同一平面里的两次旋转可以相加角度，所以

\[
\begin{aligned}
(R(i\theta)q)^\mathsf T(R(j\theta)k)
&=q^\mathsf T R(-i\theta)R(j\theta)k\\
&=q^\mathsf T R((j-i)\theta)k
\end{aligned}
\]

只要 \(q,k,\theta\) 固定，同时平移 \(i,j\) 就保留这个点积。完整模型在多组分量对上使用不同频率，各位置的输入内容仍然参与得分。这个等式也给了程序一个核对办法：分别旋转后做点积，应当和只在键上施加相对旋转的结果一致。

### 4.3 示例

先看绝对位置嵌入。令两处词元的嵌入都为 \(e=(1,0)\)，两个位置向量为 \(A_0=(0,0)\)、\(A_1=(0.5,-0.5)\)。相加后得到 \((1,0)\) 和 \((1.5,-0.5)\)。

再取 \(q=k=(1,0)^\mathsf T\)，\(\theta=\pi/4\)。相同的输入方向便于把点积变化全部归到相对旋转上。

| \(i,j\) | \(R(i\theta)q\) | \(R(j\theta)k\) | 两向量的点积 | \(q^\mathsf TR((j-i)\theta)k\) |
| --- | --- | --- | ---: | ---: |
| \(1,2\) | \((0.7071,0.7071)\) | \((0,1)\) | 0.7071 | 0.7071 |
| \(3,4\) | \((-0.7071,0.7071)\) | \((-1,0)\) | 0.7071 | 0.7071 |

![位置 1 和 2 分别旋转查询、键，再共同转回查询角度，夹角保持不变](rope-relative-rotation.svg)

图的右半边把查询转回初始方向，键保留 \(\pi/4\) 的相对旋转。公式提供了从位置算角度的方法，长序列上的实际效果还取决于训练所覆盖的位置范围。

### 4.4 代码

环境为 Python 3.12.16、NumPy 2.5.5。表中的零是数学上的精确值。代码保留浮点三角函数的结果，\(\cos(\pi/2)\) 会打印约 \(6.123\times10^{-17}\)，\(\sin(\pi)\) 会打印约 \(1.225\times10^{-16}\)。比较两个点积时使用带容差的浮点断言。

~~~python
import numpy as np


def rotation(angle):
    cosine, sine = np.cos(angle), np.sin(angle)
    return np.array([[cosine, -sine], [sine, cosine]])


def report(**values):
    for name, value in values.items():
        array = np.asarray(value)  # shape: 与输入相同，标量为 ()
        formatted = np.array2string(array, formatter={"float_kind": lambda x: f"{x:#.4g}"})
        print(f"{name} = {formatted}")


def position_demo():
    e = np.array([1., 0.])  # shape: (2,)
    A = np.array([[0., 0.], [.5, -.5]])  # shape: (2, 2)
    report(absolute=A + e)
    q, k = e, e.copy()  # each: (2,)
    theta = np.pi / 4
    for i, j in ((1, 2), (3, 4)):
        R_i, R_j = rotation(i * theta), rotation(j * theta)  # each: (2, 2)
        q_rot, k_rot = R_i @ q, R_j @ k  # each: (2,)
        relative = q @ rotation((j - i) * theta) @ k  # shape: ()
        direct = q_rot @ k_rot  # shape: ()
        report(i=i, j=j, query=q_rot, key=k_rot, direct=direct, relative=relative)
        np.testing.assert_allclose(direct, relative)


position_demo()
~~~

## 五、用额外词元汇聚序列信息

### 5.1 定义

给 \(T\) 个输入词元添加一个宽度为 \(d_{\mathrm{model}}\) 的可学习向量，输入形状变为 \((T+1)\times d_{\mathrm{model}}\)。将这个向量放在位置 \(0\)，记编码器最后一层在该位置的表示为 \(h_0\)。线性分类头用 \(C\in\mathbb R^{d_{\mathrm{model}}\times c}\) 计算 \(h_0C\)，输出 \(c\) 个类别分数。本节用 BERT 的 `[CLS]` 作为这一做法的例子。它需要最后一层的表示，以及从该位置读取其他词元的可见路径。在严格因果掩码下，前置读出词元无法读取位于它之后的内容。[BERT 原论文](https://arxiv.org/abs/1810.04805)

### 5.2 推导

按自注意力的定义，取位置 \(0\) 的查询，只算 \(P_{0,:}\) 便可以写出它在这一头收到的更新 \(\sum_jP_{0j}V_{j,:}\)。在双向编码器中，候选键可以包括其他有效位置。后续的残差、前馈层和更多编码器层也会共同改变这一行。分类损失从 \(h_0C\) 传回 \(h_0\)，使模型能在训练中调整这种汇聚方式。

平均池化按固定权重汇总有效位置。读出词元多占一个位置，但给分类头提供了一个可以学习的汇聚位置。还可以配置多个读出向量。例如 DETR 的多个对象查询通过交叉注意力读取图像表示，各自形成预测。查询数和任务设置共同限制可输出的预测个数。[DETR 原论文](https://arxiv.org/abs/2005.12872)

### 5.3 示例

输入由 `[CLS]` 和两个词元组成，跟踪读出位置的一次单头更新。给定 \(q_0=(1,0)\)，三个键为 \((0,0),(1,0),(0,1)\)，三个值为 \((0,0),(2,0),(0,4)\)，取 \(d_k=2\)。这里直接指定投影后的向量，并用单次加权和作为 \(h_0\)，便于只观察读出过程。

1. 分数为 \((0,0.7071,0)\)，权重为 \((0.2483,0.5035,0.2483)\)。
2. 三项加权值为 \((0,0),(1.007,0),(0,0.9930)\)，相加得到 \(h_0=(1.007,0.9930)\)。
3. 取 \(C=I_2\)，两个类别分数仍为 \((1.007,0.9930)\)，预测类 \(0\)。

![读出词元和内容词元进入双向编码器，分类头只读取 CLS 的最后一行表示](cls-readout.svg)

### 5.4 代码

环境为 Python 3.12.16、NumPy 2.5.5。代码只计算读出位置的一个查询，打印分数、权重、加权值与分类输出。权重与输出按四位有效数字显示。

~~~python
import numpy as np


def softmax(scores):
    shifted = scores - scores.max(axis=-1, keepdims=True)  # shape: (查询数, 键数)
    unnormalized = np.exp(shifted)  # shape: 与 shifted 相同
    return unnormalized / unnormalized.sum(axis=-1, keepdims=True)


def attention(q, k, v, mask=None):
    scores = q @ k.T / np.sqrt(q.shape[-1])  # shape: (查询数, 键数)
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores)  # shape: 与 scores 相同
    return scores, weights, weights @ v


def report(**values):
    for name, value in values.items():
        array = np.asarray(value)  # shape: 与输入相同，标量为 ()
        formatted = np.array2string(array, formatter={"float_kind": lambda x: f"{x:#.4g}"})
        print(f"{name} = {formatted}")


def cls_demo():
    q = np.array([[1., 0.]])  # shape: (1, 2)
    K = np.array([[0., 0.], [1., 0.], [0., 1.]])  # shape: (3, 2)
    V = np.array([[0., 0.], [2., 0.], [0., 4.]])  # shape: (3, 2)
    C = np.eye(2)  # shape: (2, 2)
    S, P, H = attention(q, K, V)  # shapes: (1, 3), (1, 3), (1, 2)
    logits = H @ C  # shape: (1, 2)
    report(scores=S[0], weights=P[0], weighted=P[0, :, None] * V, readout=H[0],
           logits=logits[0], predicted=int(logits[0].argmax()))


cls_demo()
~~~

## 六、残差连接怎样影响梯度

### 6.1 定义

输入 \(x_\ell\in\mathbb R^d\)，变换 \(F_\ell:\mathbb R^d\to\mathbb R^d\)。残差层输出 \(x_{\ell+1}=x_\ell+F_\ell(x_\ell)\)。首项是恒等支路，要求输入和变换结果有相同形状。推导假设 \(F_\ell\) 在讨论的位置可微，使用上一篇的分母布局。将支路换成可学习投影时，下面的恒等梯度项需换成该投影的导数。

### 6.2 推导

**第一步，写出无残差的反向链。** 普通层 \(x_{\ell+1}=F_\ell(x_\ell)\)。记分母布局的导数矩阵为 \(D_\ell\)，损失梯度为 \(g_\ell=\nabla_{x_\ell}L\)。由链式法则，

\[
g_\ell=D_\ell g_{\ell+1},\qquad
g_0=D_0D_1\cdots D_{n-1}g_n
\]

**第二步，对残差层求微分。** 逐项求导得 \(dx_{\ell+1}=dx_\ell+dF_\ell(x_\ell)\)，所以反向传播变为

\[
g_\ell=(I+D_\ell)g_{\ell+1}=g_{\ell+1}+D_\ell g_{\ell+1}
\]

恒等支路贡献一个原样传回的梯度。变换支路的导数小时，残差层的总导数接近恒等。沿多层展开，前向还有 \(x_n=x_0+\sum_{\ell=0}^{n-1}F_\ell(x_\ell)\)，可直接看到不必经过每个变换的路径。这个路径缓解梯度衰减，其他梯度项仍可能和它抵消。[残差网络中的恒等映射](https://arxiv.org/abs/1603.05027)

### 6.3 示例

取标量输入 \(x_0=1\)，上游梯度 \(g_n=1\)。普通网络每一层使用 \(F_\ell(x)=0.5x\)，每层导数为 \(0.5\)。残差网络每层使用 \(F_\ell(x)=-0.01x\)，变换支路导数为 \(-0.01\)，加上恒等项得到 \(0.99\)。

| 层数 \(n\) | 普通层的 \(g_0=0.5^n g_n\) | 残差层的 \(g_0=0.99^n g_n\) |
| ---: | ---: | ---: |
| 1 | 0.5000 | 0.9900 |
| 20 | \(9.537\times10^{-7}\) | 0.8179 |

![对数坐标下，比较普通层和小残差更新的梯度连乘](residual-gradients.svg)

这个对照说明两种导数连乘可以有多不同。若残差支路改为 \(F_\ell(x)=-x\)，则 \(1+F'_\ell(x)=0\)。有恒等支路的单层也可能把梯度完全抵消。

### 6.4 代码

环境为 Python 3.12.16、NumPy 2.5.5。示例的导数逐层相同，直接用幂实现连乘。对权重不同的层，梯度应当按反向传播顺序逐层计算。

~~~python
import numpy as np


def report(**values):
    for name, value in values.items():
        array = np.asarray(value)  # shape: 与输入相同，标量为 ()
        formatted = np.array2string(array, formatter={"float_kind": lambda x: f"{x:#.4g}"})
        print(f"{name} = {formatted}")


def residual_demo():
    g_n = 1.
    for n in (1, 20):
        report(layers=n, plain=g_n * .5**n, residual=g_n * (1 - .01)**n)
    report(cancelled=1 + (-1.))


residual_demo()
~~~

## 七、归一化控制统计尺度

### 7.1 定义

取 \(X\in\mathbb R^{B\times d}\)，每行是一组特征。归一化输出与输入同形状。设选中的统计组的均值是 \(\mu\)、方差是 \(\sigma^2\)，方差由组内中心化后的平方取平均得到。下表先省略可学习的缩放和平移，取 \(\varepsilon>0\)。

| 方法 | 统计范围 | 计算式 |
| --- | --- | --- |
| BatchNorm，训练态 | 对每列沿样本轴统计 | \((x-\mu)/\sqrt{\sigma^2+\varepsilon}\) |
| LayerNorm | 对每行沿特征轴统计 | \((x-\mu)/\sqrt{\sigma^2+\varepsilon}\) |
| RMSNorm | 对每行沿特征轴计算未中心化的二阶矩 | \(x/\sqrt{\operatorname{mean}(x^2)+\varepsilon}\) |

训练态 BatchNorm 的输出依赖同组其他样本，推理时通常使用记录的统计量。LayerNorm 和 RMSNorm 都可以独立处理每个词元向量。三种方法的公式都可以接逐特征的学习参数，RMSNorm 通常只接缩放。上表的轴是二维示例的约定，对其他数据布局要按实际张量的轴确定统计范围。[BatchNorm](https://proceedings.mlr.press/v37/ioffe15.html) · [LayerNorm](https://arxiv.org/abs/1607.06450) · [RMSNorm](https://arxiv.org/abs/1910.07467)

### 7.2 推导

**第一步，考察尺度。** 若一组特征同时乘以 \(a\)，它的方差变成 \(a^2\sigma^2\)。如果同样的放大连续发生 \(n\) 次，方差会乘 \(a^{2n}\)。对中心化的归一化输出 \(u\)，先代入 \(u=(x-\mu)/\sqrt{\sigma^2+\varepsilon}\)，再由均值的线性得到

\[
\operatorname{mean}(u)=0,\qquad
\operatorname{mean}(u^2)=\frac{\sigma^2}{\sigma^2+\varepsilon}
\]

在 \(\sigma^2\) 远大于 \(\varepsilon\) 时，二阶矩接近一。这说明归一化怎样控制子层的输入尺度。该结论适用于归一化步骤本身，后续的学习缩放和变换仍会改变尺度。

**第二步，对照 RMSNorm。** 展开方差得到 \(\operatorname{mean}(x^2)=\sigma^2+\mu^2\)。若暂忽略 \(\varepsilon\) 和学习缩放，所有特征乘同一个正数时，RMSNorm 的分子和均方根都会乘同一个数，输出保持一致。给全部特征加常量时，二阶矩和原方向一般都会改变，RMSNorm 因而仍对偏移敏感。少做均值统计和中心化使运算更简单，实际耗时取决于算子实现。[RMSNorm 原论文](https://arxiv.org/abs/1910.07467)

**第三步，确定归一化放在残差结构的哪一处。** Post-Norm 先相加再归一化，Pre-Norm 先归一化变换支路的输入。

\[
y_{\mathrm{post}}=\operatorname{Norm}(x+F(x)),
\qquad
y_{\mathrm{pre}}=x+F(\operatorname{Norm}(x))
\]

因此，Pre-Norm 的恒等支路直达本层输出，Post-Norm 的恒等支路还要经过加法后的归一化。这正对应代码里先算 \(u=\operatorname{Norm}(x)\) 或先算 \(x+F(x)\) 的顺序。原版 Transformer 采用 Post-Norm，归一化位置对训练的实际影响还与深度、初始化和训练配置有关。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS1) · [归一化位置的研究](https://proceedings.mlr.press/v119/xiong20b.html)

### 7.3 示例

取 \(X=\begin{pmatrix}1&3\\2&5\\4&6\end{pmatrix}\)，\(\varepsilon=10^{-5}\)，只观察第一行。计算每种方法所需的统计量，再代入各自的公式。

| 方法 | 所用统计量 | 第一行输出 | 仅将后两行加 \(8\) 后的第一行 |
| --- | --- | --- | --- |
| BatchNorm | 列均值 \((2.333,4.667)\)，列方差 \((1.556,1.556)\) | \((-1.069,-1.336)\) | \((-1.393,-1.409)\) |
| LayerNorm | 第一行均值 \(2.000\)，方差 \(1.000\) | \((-1.000,1.000)\) | \((-1.000,1.000)\) |
| RMSNorm | 第一行二阶矩 \(5.000\) | \((0.4472,1.342)\) | \((0.4472,1.342)\) |

改变后两行后，BatchNorm 的列均值变为 \((7.667,10.00)\)，列方差变为 \((22.89,24.67)\)。第一行本身未变，LayerNorm 与 RMSNorm 的统计量保持一致。

![三个面板分别框出 BatchNorm 的一列以及 LayerNorm 和 RMSNorm 的同一行](normalization-axes.svg)

再用同一行 \(x=(1,3)\) 对照放置位置，取 \(F(x)=2x\)，\(\operatorname{Norm}\) 为 LayerNorm。Pre-Norm 先得到 \(u=(-1.000,1.000)\)，变换支路给出 \(2u=(-2.000,2.000)\)，相加得到 \((-1.000,5.000)\)。Post-Norm 先得到 \(x+2x=(3.000,9.000)\)，再归一化为 \((-1.000,1.000)\)。

![Pre-Norm 的归一化位于变换支路，Post-Norm 的归一化位于两路相加之后](residual-norm-placement.svg)

### 7.4 代码

环境为 Python 3.12.16、NumPy 2.5.5。程序打印统计量、只改同批样本后的结果以及 Pre-Norm 与 Post-Norm 的中间量。表格和代码都在计算结束后显示四位有效数字。

~~~python
import numpy as np


def normalize(x, axis, center=True, eps=1e-5):
    centered = x - x.mean(axis=axis, keepdims=True) if center else x  # shape: 与 x 相同
    return centered / np.sqrt(np.mean(centered**2, axis=axis, keepdims=True) + eps)


def report(**values):
    for name, value in values.items():
        array = np.asarray(value)  # shape: 与输入相同，标量为 ()
        formatted = np.array2string(array, formatter={"float_kind": lambda x: f"{x:#.4g}"})
        print(f"{name} = {formatted}")


def normalization_demo():
    X = np.array([[1., 3.], [2., 5.], [4., 6.]])  # shape: (3, 2)
    eps = 1e-5
    report(batch_mean=X.mean(axis=0), batch_var=X.var(axis=0),
           batch_first=normalize(X, 0, eps=eps)[0],
           layer_mean=X[0].mean(), layer_var=X[0].var(),
           layer_first=normalize(X, 1, eps=eps)[0],
           rms_square=np.mean(X[0]**2), rms_first=normalize(X, 1, False, eps)[0])
    changed = X.copy()  # shape: (3, 2)
    changed[1:] += 8
    report(changed_mean=changed.mean(axis=0), changed_var=changed.var(axis=0),
           changed_batch=normalize(changed, 0, eps=eps)[0],
           changed_layer=normalize(changed, 1, eps=eps)[0],
           changed_rms=normalize(changed, 1, False, eps)[0])
    x = X[0]  # shape: (2,)
    u = normalize(x, 0, eps=eps)  # shape: (2,)
    post_input = x + 2*x  # shape: (2,)
    report(u=u, pre_update=2*u, pre=x + 2*u,
           post_input=post_input, post=normalize(post_input, 0, eps=eps))


normalization_demo()
~~~

下载整篇的 [components.py](components.py)，用相同的 Python 和 NumPy 版本并安装 Matplotlib 3.11.2，即可依次运行所有示例并生成十张图。

~~~bash
python components.py
~~~

下一篇把这些部件组装成[Transformer 编码器](/p/transformer-encoder/)，用一个分类问题观察同一位置怎样读取左右两侧的信息。
