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

本篇跟踪文本 `hmmmm h` 在 Transformer 中的一次计算。先用 BPE 把文本变成编号，再查嵌入表得到三个向量。后面的例子一直使用这三个位置，观察一个位置怎样按内容选择信息、怎样受掩码限制，以及残差和归一化怎样改变深层网络的计算。

## 一、从文本到输入矩阵

### 1.1 分词器与 BPE

分词器接收文本，按规则切成词元，再用词表把每个词元映射为整数编号。若切出 \(T\) 个词元，就输出长度为 \(T\) 的编号序列。模型收到编号后，才用可训练的嵌入表把它们变成向量。

| 切分方式 | 切分依据 |
| --- | --- |
| 按词、字符或字节 | 按词依赖语言的词边界，按字符或字节直接用细粒度单位。细粒度的基础词表较小，序列通常更长。 |
| BPE | 训练时合并最常见的相邻符号对，编码时复用学到的合并顺序。[子词 BPE](https://aclanthology.org/P16-1162/) |
| WordPiece | 给定词表后，从当前位置优先匹配可以使用的最长子词。[Fast WordPiece Tokenization](https://aclanthology.org/2021.emnlp-main.160/) |
| Unigram | 为子词赋予概率，按一组子词的概率乘积给切分打分。[Unigram 子词模型](https://aclanthology.org/P18-1007/) |

本文选 BPE，因为几轮相邻对统计就能展示词表是怎样学出来的。每次合并新增一个词元，并缩短含有这组符号的序列。合并次数控制词表与序列长度之间的取舍，学到的片段取决于训练语料。

### 1.2 两轮合并，再编码新文本

下面这一行是**完整的玩具训练语料**。本例按空格预切分，只统计词内相邻对，基础词表只有 `h` 和 `m`。

~~~text
hmmm hmmm hmm
~~~

观察一个 `hmmm`。将三个 `m` 记作 `m₁ m₂ m₃`，滑动窗口依次看到 `(h,m₁)`、`(m₁,m₂)` 和 `(m₂,m₃)`。后两对虽然共享 `m₂`，但起点不同，因此 `(m,m)` **计两次**。实际替换从左到右执行，合并 `m₁ m₂` 后就跳过两个旧符号，留下 `m₃`。所以 **计数允许重叠，合并只用互不重叠的对**。[子词 BPE，算法 1](https://aclanthology.org/P16-1162.pdf)

| 轮次 | 统计时的三组符号 | 整行计数 | 合并规则 |
| --- | --- | --- | --- |
| 1 | 两组 `h · m · m · m`，一组 `h · m · m` | `(h,m)` 3 次，`(m,m)` 5 次 | `m + m → mm` |
| 2 | 两组 `h · mm · m`，一组 `h · mm` | `(h,mm)` 3 次，`(mm,m)` 2 次 | `h + mm → hmm` |

把最终词表 `h, m, mm, hmm` 依次编号为 \(0,1,2,3\)。编码新文本 `hmmmm h` 时沿用这两条规则。第一个词先变成 `h · mm · mm`，再变成 `hmm · mm`。空格后的 `h` 保持原样，所以整个输入得到编号 `[3, 2, 0]`。

### 1.3 查表得到输入矩阵

嵌入表 \(E\) 的每行对应一个词元，列数 \(d_{\mathrm{model}}\) 是每个词元向量的宽度。本例指定四行两列的数便于手算，实际模型中的 \(E\) 是可训练参数。按编号 \(3,2,0\) 从 \(E\) 取行，得到三行两列的输入矩阵 \(X\)。

\[
E=\begin{pmatrix}1&1\\2&1\\0&1\\1&0\end{pmatrix},
\qquad
X=\begin{pmatrix}1&0\\0&1\\1&1\end{pmatrix}
\]

![文本经分词与词表查找变成编号，再按 3、2、0 的顺序从嵌入表取行](embedding-lookup.svg)

图的上半部分到整数编号为止，下半部分才是模型的嵌入层。编号 \(3\) 在 \(E\) 里对应最后一行，在 \(X\) 里对应第一行，因为这个词元出现在文本的开头。

## 二、一个词元怎样读取其他词元

### 2.1 用 Q 和 K 匹配，用 V 汇总内容

用三组权重投影同一个输入 \(X\)，得到 \(Q=XW_Q\)、\(K=XW_K\)、\(V=XW_V\)。在位置 \(i\)，查询 \(q_i\) 与各候选位置的键 \(k_j\) 做点积。分数描述当前查询与候选键的匹配程度。\(Q,K\) 通过不同权重投影，点积也受向量长度影响，所以它是模型学到的匹配分数，未必等同于词义相似度。

分数矩阵的行是查询，列是键。每行做 softmax 得到权重，再用这些权重对 \(V\) 的行求加权和。

\[
S=\frac{QK^\mathsf T}{\sqrt{d_k}},
\qquad P=\operatorname{softmax}_{\mathrm{row}}(S),
\qquad O=PV
\]

取 \(W_Q=W_K=I_2\)、\(W_V=\operatorname{diag}(2,1)\)。从零开始编号，位置 \(1\) 对应词元 `mm`。它的查询是 \((0,1)\)，三个键是 \(X\) 的三行，点积依次为 \(0,1,1\)。这里 \(d_k=2\)，缩放和归一化后得到如下结果，表中显示四位有效数字。

| 键的位置 | 缩放后分数 | 权重 | 对应的值 | 加权后的值 |
| ---: | ---: | ---: | --- | --- |
| 0 | 0 | 0.1978 | \((2,0)\) | \((0.3956,0)\) |
| 1 | 0.7071 | 0.4011 | \((0,1)\) | \((0,0.4011)\) |
| 2 | 0.7071 | 0.4011 | \((2,1)\) | \((0.8022,0.4011)\) |

![查询与键产生权重，再对对应的值向量加权](attention-content.svg)

将最后一列相加，位置 \(1\) 的输出为 \((1.198,0.8022)\)。位置 \(1\) 和 \(2\) 的权重相同，各自提供的值向量仍然不同。Q、K 决定取多少，V 决定取到什么。计算用完整精度，表格最后再舍入。

### 2.2 为什么点积要缩放

假设查询与键的各分量相互独立、均值为零、方差为一。乘积 \(q_rk_r\) 的均值为零，二阶矩由独立性分解为 \(\mathbb E[q_r^2]\mathbb E[k_r^2]=1\)，因此方差为一。点积是 \(d_k\) 个这样的项之和，方差相加。

\[
\operatorname{Var}(q^\mathsf T k)=d_k,\qquad
\operatorname{Var}\left(\frac{q^\mathsf T k}{\sqrt{d_k}}\right)=1
\]

对两个候选，设分数差为 \(\Delta=s_1-s_2\)，第一项的权重为 \(p=1/(1+\exp(-\Delta))\)。由链式法则，\(dp/d\Delta=p(1-p)\)。当分数差从 \(1\) 增到 \(8\)，导数从约 \(0.1966\) 降到 \(0.0003352\)。较大的分数差容易使权重饱和，误差信号就更难沿权重传回 Q 和 K。缩放抑制由维度增大带来的尺度增长。实际的 Q、K 由输入和训练参数产生，分量可能相关，分数的方差也会随训练变化。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS1)

![分数差越大，获胜项的权重越接近一，局部导数越接近零](softmax-saturation.svg)

### 2.3 在同一行分数上加因果掩码

对于生成任务，位置 \(i\) 预测下一个词元时可以读取截至当前位置的输入。仍看上面的第二行。因果掩码只改一处，把代表未来位置 \(2\) 的分数从 \(0.7071\) 改成 \(-\infty\)。然后再归一化，权重从 \((0.1978,0.4011,0.4011)\) 变为 \((0.3302,0.6698,0)\)，同一组值向量加权后得到 \((0.6605,0.6698)\)。

![同一张注意力矩阵在施加因果掩码前后的对照](causal-attention.svg)

先屏蔽再做 softmax，未来位置的指数项就不参与分母，剩下的权重仍然和为一。如果在 softmax 后直接把未来权重置零，剩下的权重和会小于一。代码也因此先应用掩码，再做归一化。

### 2.4 多头把几组读取结果拼在一起

一个头已经可以为每个位置生成一组位置权重。多头为同一个输入提供几套独立的 Q、K、V 投影，于是同一位置可以用不同的匹配方式读取内容。把每个头的输出沿特征轴拼接，再做一次投影回到 \(d_{\mathrm{model}}\)，这样输出才能与原输入做残差相加。头数增加提供了更多组匹配，固定总宽度时每头通常更窄。每个全注意力头仍要计算 \(T\times T\) 个分数。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS2)

![两头各自投影和计算注意力，保持序列长度，沿特征轴拼接后投影](multi-head-attention.svg)

## 三、位置和读出

### 3.1 绝对位置与 RoPE

同一个词元在两个位置会查到相同的嵌入。若省去位置表示和掩码，把输入的行重排，Q、K、V 和输出也只会跟着重排。原版 Transformer 给每个位置生成一个与词元嵌入等宽的向量，并在编码器、解码器的输入端将两个向量相加。

#### 3.1.1 原版 Transformer 的正弦位置编码

记位置编号为 \(p\)，模型宽度为 \(d_{\mathrm{model}}\)。从零开始编号，将特征维按 \(2r,2r+1\) 配成对。每一对用同一个角频率 \(\omega_r\)，偶数维取正弦，奇数维取余弦。

\[
\omega_r=10000^{-2r/d_{\mathrm{model}}},
\qquad
\mathrm{PE}(p,2r)=\sin(p\omega_r),
\qquad
\mathrm{PE}(p,2r+1)=\cos(p\omega_r)
\]

例如 \(d_{\mathrm{model}}=4\) 时，低维对变化较快，高维对变化较慢。两对维度的角频率分别为 \(1\) 和 \(0.01\)。位置 \(0\) 的编码是 \((0,1,0,1)\)。位置 \(4\) 对应的两个角度是 \(4\) 和 \(0.04\) 弧度，编码约为 \((-0.7568,-0.6536,0.03999,0.9992)\)。同一个词元出现在这两个位置时，会加上不同的向量。

同一对维度上，两个位置向量的点积由三角恒等式化为 \(\cos((p-p')\omega_r)\)，因此也包含相对距离的信息。固定公式可以为新位置计算向量，实际外推效果仍取决于训练。可学习的位置表则为每个预留位置维护一个可训练向量，直接索引范围由表长决定。[Transformer 原论文，第 3.5 节](https://arxiv.org/html/1706.03762#S3.SS5)

#### 3.1.2 RoPE 在注意力打分中使用位置

RoPE 把位置放进查询与键的点积。先看一个二维特征对，逆时针旋转 \(\alpha\) 的矩阵是

\[
R(\alpha)=
\begin{pmatrix}
\cos\alpha & -\sin\alpha\\
\sin\alpha & \cos\alpha
\end{pmatrix}
\]

**旋转角怎么选。** 设每个注意力头中参与旋转的维数为 \(d_{\mathrm{rot}}\)，将它们分成 \(d_{\mathrm{rot}}/2\) 对，从 \(r=0\) 开始编号。第 \(r\) 对的角频率为 \(\theta_r\)，也就是位置每前进一格时增加的转角，位置 \(p\) 上的实际转角为 \(\phi_{p,r}\)。RoFormer 原论文使用以下频率表。[RoFormer，第 3.3 节](https://arxiv.org/html/2104.09864#S3.SS3)

\[
\theta_r=10000^{-2r/d_{\mathrm{rot}}},
\qquad
\phi_{p,r}=p\theta_r
\]

固定一对维度，位置从 \(p\) 走到 \(p+1\)，转角增加固定的 \(\theta_r\)，所以沿位置是等差变化。跨维度对看，相邻频率的比值是 \(10000^{-2/d_{\mathrm{rot}}}\)，小于一，所以频率是等比递减的。对应的波长 \(2\pi/\theta_r\) 是等比递增的。

例如 \(d_{\mathrm{rot}}=8\) 时，四个频率为 \(1,0.1,0.01,0.001\) 弧度每位置。到位置 \(4\) 时，四组转角分别是 \(4,0.4,0.04,0.004\) 弧度。不同频率让一部分维度对随位置快速变化，另一部分在更大的位置跨度上才转完一圈。

**为什么点积依赖相对位置。** 固定一对维度，简记它的频率为 \(\theta\)。查询在位置 \(i\) 时旋转 \(i\theta\)，键在位置 \(j\) 时旋转 \(j\theta\)。用 \(R(i\theta)^\mathsf T=R(-i\theta)\) 和旋转角可相加的性质，得到

\[
\begin{aligned}
(R(i\theta)q)^\mathsf T(R(j\theta)k)
&=q^\mathsf T R(-i\theta)R(j\theta)k\\
&=q^\mathsf T R((j-i)\theta)k
\end{aligned}
\]

相对旋转的等式对每一对维度分别成立，只用到了同一对里的 Q 和 K 采用相同的角频率。跨维度对的等比频率表用于提供不同的距离尺度。

为便于手算，单独取 \(q=k=(1,0)^\mathsf T\)、\(\theta=\pi/4\)。位置取 \(1,2\) 时，两个向量的夹角是 \(\pi/4\)，点积为 \(0.7071\)。同时移到位置 \(3,4\)，角差保持一致，点积仍为 \(0.7071\)。这个等式描述固定 \(q,k\) 时旋转带来的位置依赖，实际模型的分数还取决于输入内容。[RoFormer](https://arxiv.org/abs/2104.09864)

![分别旋转查询和键，再把两者共同转回查询的角度，相对夹角保持一致](rope-relative-rotation.svg)

### 3.2 用额外词元读取整个输入

序列分类要从多个位置得到一个供分类头使用的向量。可以对有效位置做平均池化，也可以加一个专门读出的位置。BERT 将 `[CLS]` 放在开头，训练时让它的查询读取其他有效位置，分类头只使用它最后一层的表示。这样汇聚权重可以随内容学习，代价是多占一个序列位置。在严格因果结构里，前置读出词元看不到后面的词元。要汇聚整个前缀，可以在内容之后读出。类似地，DETR 用多个可学习对象查询经交叉注意力读取图像特征，各自承担一个输出位置。[BERT](https://arxiv.org/abs/1810.04805) · [DETR](https://arxiv.org/abs/2005.12872)

![分类词元和普通词元进入双向编码器，分类头读取 CLS 对应的最后一层输出](cls-readout.svg)

## 四、怎样把子层堆深

### 4.1 残差怎样给梯度留一条直接路径

普通层写成 \(x_{\ell+1}=F_\ell(x_\ell)\)。沿用分母布局，记 \(D_\ell\) 为 \(F_\ell\) 对输入的导数矩阵，损失梯度记为 \(g_\ell=\nabla_{x_\ell}L\)。链式法则给出 \(g_\ell=D_\ell g_{\ell+1}\)，连续经过多层就要连乘多个导数。如果这些导数在有关方向上都收缩，梯度会随深度变小。

残差层写成 \(x_{\ell+1}=x_\ell+F_\ell(x_\ell)\)。对两项分别求微分，得到 \(dx_{\ell+1}=dx_\ell+dF_\ell(x_\ell)\)，所以

\[
g_\ell=(I+D_\ell)g_{\ell+1}
=g_{\ell+1}+D_\ell g_{\ell+1}
\]

第一项由恒等支路直接传回，第二项经过变换支路。在标量例子中，普通层的导数若每层为 \(0.5\)，20 层后的梯度系数是 \(0.5^{20}\approx9.537\times10^{-7}\)。若每层残差支路的导数是 \(-0.01\)，总导数为 \(0.99\)，20 层后的系数约为 \(0.8179\)。若变换导数恰好为 \(-1\)，恒等项也会被抵消。残差连接提供直接路径，不能给任何权重下的梯度保证一个正下界。[残差网络中的恒等映射](https://arxiv.org/abs/1603.05027)

![用对数轴比较普通变换与小残差更新的梯度连乘](residual-gradients.svg)

### 4.2 三种归一化在什么范围内统计

若一组特征同时乘以 \(a\)，方差会乘 \(a^2\)。类似的尺度变化重复发生时，下一层接收的信号可能持续放大或缩小。若对这一组特征做 \(u=(x-\mu)/\sqrt{\sigma^2+\varepsilon}\)，则 \(\operatorname{mean}(u)=0\)，且 \(\operatorname{mean}(u^2)=\sigma^2/(\sigma^2+\varepsilon)\)。后者在方差远大于 \(\varepsilon\) 时接近一。这个结果描述归一化本身，后面的变换和可学习缩放还会改变尺度。

下表以二维矩阵为例，暂略去可学习的缩放和平移。

| 方法 | 哪些数参与统计 | 基本计算 |
| --- | --- | --- |
| BatchNorm，训练态 | 同一列特征的多行样本 | 减列均值，除以 \(\sqrt{\sigma^2+\varepsilon}\) |
| LayerNorm | 同一行的各个特征 | 减行均值，除以 \(\sqrt{\sigma^2+\varepsilon}\) |
| RMSNorm | 同一行的各个特征 | 原值除以 \(\sqrt{\operatorname{mean}(x^2)+\varepsilon}\) |

![第一幅图框出 BatchNorm 使用的特征列，后两幅图框出 LayerNorm 和 RMSNorm 使用的一行](normalization-axes.svg)

用三行 \((1,3),(2,5),(4,6)\) 和 \(\varepsilon=10^{-5}\) 检查第一行。按列计算的 BatchNorm 得到 \((-1.069,-1.336)\)。LayerNorm 用第一行的均值 \(2\)、方差 \(1\) 得到 \((-1.000,1.000)\)。RMSNorm 用第一行的均方 \(5\) 得到 \((0.4472,1.342)\)。把后两行同时加 \(8\)，BatchNorm 的第一行变为 \((-1.393,-1.409)\)，另两种方法的第一行保持原样。推理时，BatchNorm 通常使用训练中累计的统计量。[BatchNorm](https://proceedings.mlr.press/v37/ioffe15.html) · [LayerNorm](https://arxiv.org/abs/1607.06450)

RMSNorm 用的二阶矩满足 \(\operatorname{mean}(x^2)=\sigma^2+\mu^2\)。忽略 \(\varepsilon\) 和学习缩放时，将所有分量同时乘一个正数，分子和分母的变化会抵消。给同一组分量加常量时，输出一般会改变。RMSNorm 省去均值统计和中心化，保留了对整体偏移的敏感性，实际运行时间仍取决于算子和设备。[RMSNorm](https://arxiv.org/abs/1910.07467)

### 4.3 归一化在残差加法的哪一边

记 \(\mathcal N\) 为归一化，\(F\) 为注意力或前馈变换。两种写法的输入和输出形状相同。

\[
y_{\mathrm{pre}}=x+F(\mathcal N(x)),
\qquad
y_{\mathrm{post}}=\mathcal N(x+F(x))
\]

![Pre-Norm 的归一化只在变换支路上，Post-Norm 的归一化位于加法之后](residual-norm-placement.svg)

#### 4.3.1 反向传播先经过哪里

从图中的输出向左读。沿用 4.1 的分母布局，以 \(D_f(a)\) 表示 \(f\) 在输入 \(a\) 处的导数矩阵，以 \(g_y\) 表示上游梯度。Pre-Norm 先经过加法节点，两条支路各收到一份 \(g_y\)。变换支路先反传过 \(F\)，再反传过 \(\mathcal N\)。Post-Norm 先反传过 \(\mathcal N\)，加法节点把所得梯度分给两条支路。按链式法则，两种输入梯度分别为

\[
\begin{aligned}
g_x^{\mathrm{pre}}
&=g_y+D_{\mathcal N}(x)D_F(\mathcal N(x))g_y,\\
g_x^{\mathrm{post}}
&=(I+D_F(x))D_{\mathcal N}(x+F(x))g_y.
\end{aligned}
\]

把 \(m\) 个 Pre-Norm 子层的导数矩阵连乘，每个因子都是 \(I\) 加上变换支路的导数。展开时，从每个因子取 \(I\) 得到一项完整的恒等映射。它把堆叠末端的上游梯度原样传回输入，其他项仍可与它相消或叠加，因此总梯度的范数没有由此得到正下界。Post-Norm 每层的两条反传支路都要经过该层的归一化。跨层连乘时，这些归一化矩阵与各层的残差导数交替出现。

#### 4.3.2 LayerNorm 怎样改变梯度

取一个位置的 \(d\) 维特征 \(a\)，暂略可学习缩放和平移。设 \(P=I-\mathbf 1\mathbf 1^\mathsf T/d\) 为中心化矩阵，\(c=Pa\)，\(s=\sqrt{c^\mathsf T c/d+\varepsilon}>0\)，\(u=c/s\)。对中心化和平方根分别求微分，再代入商的求导公式。

\[
\begin{aligned}
\mathrm dc&=P\,\mathrm da,\\
\mathrm ds&=\frac{c^\mathsf T\mathrm dc}{d\,s}
=\frac{c^\mathsf T\mathrm da}{d\,s},\\
\mathrm du&=\frac{\mathrm dc}{s}-\frac{c}{s^2}\,\mathrm ds\\
&=\frac{1}{s}\left(P-\frac{uu^\mathsf T}{d}\right)\mathrm da.
\end{aligned}
\]

第二行用了 \(c^\mathsf T P=c^\mathsf T\)。最后一行的系数矩阵对称，在分母布局下仍是同一个矩阵。将它乘以全一向量 \(\mathbf 1\)，结果为零。乘以非零的 \(c\)，得到 \((\varepsilon/s^3)c\)，所以径向分量只在 \(\varepsilon=0\) 时被完全消去。与这两个方向都正交的分量乘以 \(1/s\)，当 \(s<1\) 时会放大。

例如取 \(x=(1,0,-1)^\mathsf T\)、\(F(a)=2a\)、\(\varepsilon=10^{-5}\) 和 \(g_y=\mathbf 1\)。两种结构的 LayerNorm 输入分别为 \(x\) 和 \(3x\)，但它们都会消去均值方向。Pre-Norm 的变换支路传回零，恒等支路传回 \((1,1,1)^\mathsf T\)。Post-Norm 在到达加法节点前就把 \(g_y\) 变为零，所以两条支路传回的都是零。

原版 Transformer 用 Post-Norm 和学习率预热。Xiong 等人在其初始化假设下发现，原版 Post-Norm 结构靠近输出层的参数梯度在初始化时偏大。预热让训练以较小的学习率起步，限制早期的更新幅度。这个结果依赖具体的初始化和模型结构，单个 LayerNorm 的 \(1/s\) 无法给出通用的预热要求或可训练深度。[Transformer 原论文](https://arxiv.org/html/1706.03762#S5.SS3) · [归一化位置与预热](https://proceedings.mlr.press/v119/xiong20b.html)

#### 4.3.3 残差流的尺度与归一化变体

Pre-Norm 的主干不断累加更新 \(\Delta_\ell=F_\ell(\mathcal N(x_\ell))\)，因此 \(x_m=x_0+\sum_{\ell=0}^{m-1}\Delta_\ell\)。若 \(x_0\) 固定，各层更新零均值、互不相关且有相近的期望平方范数，展开平方后交叉项的期望为零，\(\mathbb E\|x_m\|^2\) 随层数近似线性增长，范数的均方根按 \(\sqrt m\) 增长。方向一致的更新可以累加得更快，反向更新也可以抵消。若主干尺度增长而单层更新幅度相近，后续层的更新相对于主干就会变小。

GPT-2 在堆叠末尾、词表投影之前加了一次归一化，用来控制预测头的输入尺度。来自预测头的梯度也会经过这次归一化，随后才进入各子层的反传路径。[GPT-2 模型实现](https://github.com/openai/gpt-2/blob/master/src/model.py#L147-L155)

| 结构 | 单个残差子层 | 归一化作用的位置 |
| --- | --- | --- |
| DeepNorm | \(\operatorname{LN}(\alpha x+F(x))\) | 缩放恒等支路后相加，再归一化 |
| Gemma 2 | \(x+\mathcal N_{\mathrm{out}}(F(\mathcal N_{\mathrm{in}}(x)))\) | 变换支路的输入和输出各做一次 RMSNorm |
| OLMo 2 | \(x+\operatorname{RMSNorm}(F(x))\) | 只看残差支路结构时，在变换之后、加法之前做 RMSNorm |

DeepNorm 保留加法之后的 LayerNorm，并将残差缩放与部分权重的初始化缩放配合使用。论文在其机器翻译设置中训练到了 1,000 层。Gemma 2 和 OLMo 2 都保留直达加法节点的恒等支路，归一化控制的是加回主干的更新，累加后的主干仍可改变尺度。OLMo 2 的报告还单独讨论了对查询和键的归一化。[DeepNet](https://arxiv.org/html/2203.00555) · [Gemma 2](https://arxiv.org/html/2408.00118#S2) · [OLMo 2](https://arxiv.org/html/2501.00656#S3.SS3.SSS2)

## 五、实验复现

下面只保留本篇贯穿的注意力计算。`mask` 为真表示可见。先屏蔽，再沿行减最大分数后取指数。减去同一常数使分子和分母同时乘相同的因子，softmax 保持等价，并避免指数上溢。这个示例的因果掩码每行保留当前位置，分母有至少一项为一。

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

X = np.array([[1., 0.], [0., 1.], [1., 1.]])  # shape: (3, 2)
V = X @ np.diag([2., 1.])  # shape: (3, 2)
mask = np.tril(np.ones((3, 3), dtype=bool))  # shape: (3, 3)
formatter = {"float_kind": lambda value: f"{value:.4g}"}
for visible in (None, mask):
    _, P, O = attention(X, X, V, visible)  # P: (3, 3); O: (3, 2)
    weights = np.array2string(P[1], formatter=formatter)
    output = np.array2string(O[1], formatter=formatter)
    print("weights:", weights, "output:", output)
~~~

在 Apple Silicon Mac 上用 Python 3.12.16、NumPy 2.5.5、Matplotlib 3.11.2 运行 [components.py](components.py)，即可打印 BPE、注意力、位置旋转与归一化的中间结果并生成本文十张图。RoPE 手算中的理论零值在浮点输出里可能显示为 \(10^{-16}\) 量级的小数。4.3 的梯度示例打印前舍入到小数点后 12 位，以显示理论上的零分量。

~~~bash
python components.py
~~~

下一篇用这些部件组装 [Transformer 编码器](/p/transformer-encoder/)，观察一个位置怎样利用左右两侧的信息。
