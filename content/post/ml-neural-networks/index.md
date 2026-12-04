---
title: "机器学习算法（二）：神经网络与激活函数"
slug: ml-neural-networks
date: "2026-12-04"
lastmod: "2026-12-04"
draft: false
description: "从仿射变换和 XOR 出发，用 NumPy 实现三层网络与 SGD，再介绍激活函数、残差连接与归一化。"
categories:
    - 机器学习与深度学习
tags:
    - 机器学习
    - 神经网络
    - NumPy
---

全连接层反复使用同一个式子 \(z=Wx+b\)。如果只将这样的层叠起来，整个模型仍可写成一次仿射变换。本文用 XOR 分类说明这个限制，再加入激活函数，用 NumPy 写出前向传播、反向传播和 SGD。最后介绍残差连接，以及 BatchNorm 与 LayerNorm 怎样处理一批数据。

## 一、从仿射变换到全连接层

标量方程 \(y=wx+b\) 将一个输入变成一个输出。输入为 \(d\) 维列向量时，一个输出就是各输入的加权和加偏置。若需要 \(m\) 个输出，就把 \(m\) 组权重按行排成矩阵。

\[
z=Wx+b,\qquad z_j=\sum_{k=1}^{d}W_{jk}x_k+b_j.
\]

\(W\) 有 \(m\) 行、\(d\) 列。第 \(j\) 行用于计算第 \(j\) 个输出，每个输出都可以使用全部输入特征，这就是「全连接」的含义。\(Wx+b\) 是仿射变换，若 \(b=0\)，才是线性变换。

NumPy 实现把一批样本按行存入 \(X\)，因此批量写法为 \(Z=XW^\mathsf T+b\)。若 \(X\) 的形状是 \((N,d)\)，则 \(W^\mathsf T\) 的形状为 \((d,m)\)，输出 \(Z\) 的形状为 \((N,m)\)。偏置 \(b\) 在加法时广播到每一行。

## 二、偏置的增广表示

给输入末尾追加一个恒为 \(1\) 的分量，把偏置拼成权重矩阵的最后一列，原式便可写成一次矩阵乘法。

\[
\widetilde x=\begin{bmatrix}x\\1\end{bmatrix},\qquad
\widetilde W=\begin{bmatrix}W&b\end{bmatrix},\qquad
\widetilde W\widetilde x=Wx+b.
\]

例如，取 \(x=(1,2)^\mathsf T\)，两行权重分别为 \((2,-1)\) 和 \((1,3)\)，偏置为 \((4,-2)^\mathsf T\)。两种写法都得到 \((4,5)^\mathsf T\)。

~~~python
import numpy as np

X = np.array([[1, 2]])
W = np.array([[2, -1], [1, 3]])
b = np.array([4, -2])
X_aug = np.column_stack((X, np.ones(len(X))))
W_aug = np.column_stack((W, b))
np.testing.assert_array_equal(X @ W.T + b, X_aug @ W_aug.T)
~~~

下面的训练代码分别保存 \(W\) 和 \(b\)，方便辨认各参数的形状及梯度。

## 三、线性不可分与特征映射

如果两层之间没有激活函数，把第一层代入第二层便有

\[
W_2(W_1x+b_1)+b_2=(W_2W_1)x+W_2b_1+b_2.
\]

因此，继续增加仿射层，模型仍只有一次仿射变换的表达能力。对于输出一个实数得分、以零为分类阈值的模型，二维决策边界至多是一条直线。

XOR 的输入是 \((0,0),(0,1),(1,0),(1,1)\)。两个坐标相同时类别为 \(0\)，不同时为 \(1\)。两类各自连接起来的线段在正方形中心相交，因而找不到一条直线将两类完全分开。

![左图是二维 XOR 数据，右图将样本映射到三维后用一个平面分开两类](xor-feature-map.svg)

构造特征映射 \(u=(x_1,x_2,x_1x_2)\)。映射后的四点代入 \(s=u_1+u_2-2u_3\)，输入的两个坐标相等时得分为 \(0\)，不等时得分为 \(1\)，所以平面 \(s=0.5\) 可以分开两个类别。左图说明原坐标中的限制，右图展示变换后的分隔方式。新增的乘积项改变了样本的表示，单纯增加维数并不能保证线性可分。

神经网络可以用可学习的权重和非线性激活构造特征。本文选用 ReLU，即 \(\phi(z)=\max(0,z)\)。把它插在两个仿射层之间，整个模型就具有非线性的表达能力。

用两个 ReLU 单元就能手算一个 XOR 分类器。先令 \(s=x_1+x_2\)，再计算两个隐藏特征和输出得分：

\[
h_1=\operatorname{ReLU}(s),\qquad
h_2=\operatorname{ReLU}(s-1),\qquad
z_2=h_1-2h_2-\tfrac12.
\]

| 输入 \((x_1,x_2)\) | 两个隐藏特征 \((h_1,h_2)\) | 输出得分 \(z_2\) | 预测类别 |
| --- | --- | ---: | ---: |
| \((0,0)\) | \((0,0)\) | \(-0.5\) | 0 |
| \((0,1)\) | \((1,0)\) | \(0.5\) | 1 |
| \((1,0)\) | \((1,0)\) | \(0.5\) | 1 |
| \((1,1)\) | \((2,1)\) | \(-0.5\) | 0 |

以 \(z_2=0\) 为阈值即可分对四个点。第二个隐藏单元只有在 \(s\) 大于 \(1\) 时才产生正输出，因此最后一层可以把 \((1,1)\) 的得分拉回阈值以下。这个例子中的权重由我们指定。接下来的实验会从随机权重出发，让 SGD 学习一个同样能分开四点的网络。

## 四、用 NumPy 实现三层网络

按输入层、隐藏层和输出层计，本文使用 \(2\to4\to1\) 网络，包含两组可训练参数。隐藏层的四个输出经过 ReLU，最后一层输出一个 logit \(Z_2\)，sigmoid 将其转换为正类概率 \(P\)。

\[
Z_1=XW_1^\mathsf T+b_1,\qquad
H=\operatorname{ReLU}(Z_1),\qquad
Z_2=HW_2^\mathsf T+b_2.
\]

以 \(N\) 个样本为例，\(X\)、\(H\)、\(Z_2\) 的形状依次为 \((N,2)\)、\((N,4)\)、\((N,1)\)。两组权重分别为 \(4\times2\) 和 \(1\times4\)。

~~~python
def forward(x, params):
    w1, b1, w2, b2 = params
    z1 = x @ w1.T + b1
    h = np.maximum(z1, 0)
    return z1, h, h @ w2.T + b2
~~~

**先看单个样本。** 用 \(\ell\) 表示单样本损失，\(z_{1j}\) 表示第 \(j\) 个隐藏单元在激活前的值，\(h_j=\operatorname{ReLU}(z_{1j})\)。输出层只有一个单元，记其连接到第 \(j\) 个隐藏单元的权重为 \(w_{2j}\)。输出 logit 为 \(z_2=\sum_j w_{2j}h_j+b_2\)。

沿用[第一篇的二元交叉熵](/p/ml-loss-functions/)，损失对 logit 的导数为 \(\partial\ell/\partial z_2=p-y\)。从输出层的加权和直接得到三个局部导数：

\[
\frac{\partial z_2}{\partial w_{2j}}=h_j,\qquad
\frac{\partial z_2}{\partial b_2}=1,\qquad
\frac{\partial z_2}{\partial h_j}=w_{2j}.
\]

将前两项分别乘以 \(\partial\ell/\partial z_2\)，得到输出层的参数梯度：

\[
\frac{\partial\ell}{\partial w_{2j}}=(p-y)h_j,
\qquad
\frac{\partial\ell}{\partial b_2}=p-y.
\]

接着沿隐藏单元向后算。记 \(r_j=\operatorname{ReLU}'(z_{1j})\)，正输入处取 \(1\)，负输入处取 \(0\)。零点不可导，代码取 \(0\)。把输出层和 ReLU 的局部导数依次相乘：

\[
\frac{\partial\ell}{\partial z_{1j}}
=\frac{\partial\ell}{\partial z_2}
 \frac{\partial z_2}{\partial h_j}
 \frac{\partial h_j}{\partial z_{1j}}
=(p-y)w_{2j}r_j.
\]

第一层第 \(j\) 个单元的预激活值为 \(z_{1j}=\sum_k W_{1,jk}x_k+b_{1j}\)。它对权重 \(W_{1,jk}\) 的局部导数是 \(x_k\)，对偏置 \(b_{1j}\) 的局部导数是 \(1\)。再乘上刚算出的 \(\partial\ell/\partial z_{1j}\)：

\[
\frac{\partial\ell}{\partial W_{1,jk}}=(p-y)w_{2j}r_jx_k,
\qquad
\frac{\partial\ell}{\partial b_{1j}}=(p-y)w_{2j}r_j.
\]

**再写成批量矩阵。** 对 \(N\) 个样本的损失取平均，记 \(G_2=(P-Y)/N\)。它是 \(N\times1\) 的矩阵，每行对应一个样本对输出 logit 的梯度。输出层权重梯度通过 \(G_2^\mathsf T H\) 汇总，偏置梯度通过求和汇总。这里 \(\mathbf 1_N\) 表示长度为 \(N\) 的全一列向量。

\[
\nabla_{W_2}L=G_2^\mathsf T H,\qquad
\nabla_{b_2}L=G_2^\mathsf T\mathbf 1_N.
\]

令 \(R\) 为与 \(Z_1\) 同形状的 ReLU 导数矩阵。\(G_2W_2\) 把每个样本的梯度传回四个隐藏单元，再与 \(R\) 逐元素相乘：

\[
G_1=(G_2W_2)\odot R.
\]

最后，把每个隐藏单元的梯度与对应样本的输入相乘并求和，得到第一层的参数梯度：

\[
\nabla_{W_1}L=G_1^\mathsf T X,\qquad
\nabla_{b_1}L=G_1^\mathsf T\mathbf 1_N.
\]

下面的代码按同样的顺序计算。偏置梯度用沿样本轴求和实现。

~~~python
def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


def gradients(x, y, params):
    _, _, w2, _ = params
    z1, h, z2 = forward(x, params)
    p = sigmoid(z2)
    g2 = (p - y) / len(x)
    g1 = (g2 @ w2) * (z1 > 0)
    return g1.T @ x, g1.sum(axis=0), g2.T @ h, g2.sum(axis=0)
~~~

完整脚本用中心有限差分核对每个参数的梯度。核对在没有碰到 ReLU 折点的初始化处进行。

## 五、用 SGD 拟合 XOR

每轮随机排列四个样本，每次用一个样本计算梯度并更新参数。学习率为 \(0.05\)，训练 \(3000\) 轮。两个模型使用相同的初始权重和样本顺序，对照模型直接令 \(H=Z_1\)。

~~~python
for _ in range(3000):
    for i in rng.permutation(len(X)):
        grads = gradients(X[i:i + 1], Y[i:i + 1], params)
        for param, grad in zip(params, grads):
            param -= 0.05 * grad
~~~

| 隐藏层 | 最终平均二元交叉熵 | 正确分类数 |
| --- | ---: | ---: |
| 仅仿射变换 | 0.693147 | 2/4 |
| ReLU | 0.003768 | 4/4 |

![两种模型的分类区域和训练损失。带 ReLU 的模型在四个点上均预测正确](xor-training.svg)

蓝、绿背景是模型预测的类别，圆点和方点是真实类别。带 ReLU 的模型中，对角线上的同类点落在同色区域，分界线已不局限于一条直线。右图是每轮结束后在四个点上计算的平均损失。\(2/4\) 是这次运行的结果，线性不可分保证的是任何仿射判别边界都无法四点全对。这四个点检验的是拟合能力。

## 六、常用激活函数、门控与输出变换

### 6.1 逐元素激活

选择隐藏层激活时，可以比较输出范围、负输入怎样处理，以及导数在各个输入区间有多大。图中蓝实线为函数，绿虚线为导数，各面板的纵轴尺度单独设置。

![Sigmoid、tanh、ReLU、Leaky ReLU、GELU 和 SiLU 的函数及导数](activation-curves.svg)

| 函数 | 数学形式 | 性质与用途 |
| --- | --- | --- |
| Sigmoid | \(\sigma(z)=(1+e^{-z})^{-1}\) | 输出在 \((0,1)\)，可把单个 logit 转为正类概率。导数为 \(\sigma(z)(1-\sigma(z))\)，在两端趋于零。 |
| Tanh | \(\tanh z\) | 输出在 \((-1,1)\)，关于原点对称。导数为 \(1-\tanh^2 z\)，绝对输入较大时趋于零。 |
| ReLU | \(\max(0,z)\) | 正半轴斜率为 \(1\)，负半轴斜率为 \(0\)。某个单元若对所有训练输入一直处于负半轴，这条支路便不会传回梯度。 |
| Leaky ReLU | \(\max(\alpha z,z)\)，其中 \(\alpha\in(0,1)\) | 负半轴保留斜率 \(\alpha\)，图中取 \(0.1\)。 |
| GELU | \(z\Phi(z)\)，\(\Phi\) 是标准正态分布的 CDF | 平滑地调节输入的保留程度。导数为 \(\Phi(z)+z\varphi(z)\)，其中 \(\varphi\) 为标准正态密度。见 [GELU 原论文](https://arxiv.org/abs/1606.08415)。 |
| SiLU | \(z\sigma(z)\) | 用 sigmoid 对输入进行平滑缩放。导数为 \(\sigma(z)+z\sigma(z)(1-\sigma(z))\)。 |

### 6.2 门控单元：GLU、ReGLU、GEGLU 与 SwiGLU

对同一个输入 \(x\) 做两次仿射变换。内容支路得到 \(u=W_u x+b_u\)，门控支路得到 \(v=W_v x+b_v\)。两条支路的输出维数相同。对 \(v\) 做逐元素激活，再与 \(u\) 逐元素相乘，得到门控输出

\[
h=u\odot\phi(v).
\]

四种写法共用这两条支路，只更换门控支路的激活函数。门控结构也可以用于 Transformer 的前馈层，后面再讨论完整的前馈层。见 [GLU 原论文](https://arxiv.org/abs/1612.08083)与 [GLU Variants Improve Transformer](https://arxiv.org/abs/2002.05202)。

| 单元 | 门控函数 \(\phi\) | 门控值的特点 |
| --- | --- | --- |
| GLU | Sigmoid | 在 \(0\) 和 \(1\) 之间，按比例衰减内容支路。 |
| ReGLU | ReLU | 门控输入为负时将对应通道置零，门控输入大于 \(1\) 时可以放大。 |
| GEGLU | GELU | 平滑变化，门控输入为负时仍可能得到小的负值。 |
| SwiGLU | SiLU，即 \(v\sigma(v)\) | 同样平滑，允许负门控值，也能在正半轴放大内容。 |

例如，内容支路输出 \(u=(2,3)\)，门控支路输出 \(v=(-1,2)\)。ReGLU 的门控值为 \((0,2)\)，所以结果是 \((0,6)\)。这一组输入同时展示了关闭和放大两个通道。GLU 的门控值约为 \((0.269,0.881)\)，两个通道则都被衰减。

~~~python
from math import erf
import numpy as np

u = np.array([2., 3.])
v = np.array([-1., 2.])
sigmoid_v = 1 / (1 + np.exp(-v))
gelu_v = 0.5 * v * (1 + np.array([erf(t / np.sqrt(2)) for t in v]))

print(u * sigmoid_v)           # GLU
print(u * np.maximum(v, 0))    # ReGLU
print(u * gelu_v)              # GEGLU
print(u * v * sigmoid_v)       # SwiGLU
~~~

### 6.3 Softmax 与类别概率

softmax 将一组互斥类别的得分转成概率。给定 \(K\) 个 logits，令 \(m=\max_j z_j\)，则

\[
p_k=\frac{\exp(z_k-m)}{\sum_{j=1}^{K}\exp(z_j-m)}.
\]

分子和分母同乘常数不会改变结果。减去 \(m\) 可以避免大的正数取指数时溢出。得分 \((\ln2,\ln3,\ln5)\) 对应概率 \((0.2,0.3,0.5)\)，若真实类别为第二类，交叉熵就是 \(-\ln0.3\)。这里的归一化发生在同一个样本的类别轴上。

## 七、残差连接

残差块将输出写为 \(y=x+F(x)\)。输入 \(x\) 经恒等支路传到加法节点，\(F(x)\) 经变换支路传到同一节点。如果形状不同，可以用投影 \(P(x)\) 对齐，得到 \(y=P(x)+F(x)\)。

![输入分成恒等支路和变换支路，两条支路在加法节点合并](residual-block.svg)

上支路直接传递输入，下支路学习改变量。若 \(F(x)=0\)，块就实现恒等映射。在恒等支路的情形，设 \(g=\nabla_y L\)，\(J_F(x)\) 是 \(F\) 对输入的雅可比矩阵，则

\[
\nabla_x L=g+J_F(x)^\mathsf T g.
\]

第一项来自恒等支路，梯度可以直接传回。第二项来自变换支路。两项仍可能相互抵消，实际梯度大小取决于 \(F\) 和上游梯度。见 [ResNet 原论文](https://arxiv.org/abs/1512.03385)。

## 八、BatchNorm 与 LayerNorm

前一层的输出会成为后一层的输入。若这些数值的中心或尺度随训练变化，后一层接收到的输入也会变化。归一化先按选定范围重新中心化、调整尺度，再由可学习的参数决定传给下一层的数值范围。

两种归一化都先减去均值，除以带有稳定常数 \(\varepsilon\) 的标准差，再用可学习的 \(\gamma,\beta\) 缩放和移动结果。

\[
\widehat x=\frac{x-\mu}{\sqrt{v+\varepsilon}},\qquad y=\gamma\widehat x+\beta.
\]

区别在于均值 \(\mu\) 和方差 \(v\) 的统计范围。设全连接层输入 \(X\) 有 \(N\) 行样本、\(D\) 列特征。

| 方法 | 训练时 | 推理时 |
| --- | --- | --- |
| BatchNorm | 每列特征跨批次样本统计，沿轴 \(0\) 计算。 | 通常使用训练中累计的运行均值和方差。见 [BatchNorm 原论文](https://proceedings.mlr.press/v37/ioffe15.html)。 |
| LayerNorm | 对每行样本的特征统计，在此例中沿轴 \(1\) 计算。 | 对当前样本的同一组特征重新统计。见 [LayerNorm 原论文](https://arxiv.org/abs/1607.06450)。 |

取 \(\gamma=1,\beta=0\)。第二幅图中每列各用一组统计量，第三幅图中每行各用一组统计量。

![同一三行两列矩阵分别按列和按行归一化的结果](normalization-axes.svg)

~~~python
def normalize(x, axis, gamma=1., beta=0., eps=1e-5):
    mean = x.mean(axis=axis, keepdims=True)
    var = x.var(axis=axis, keepdims=True)
    return gamma * (x - mean) / np.sqrt(var + eps) + beta

x = np.array([[1., 3.], [2., 5.], [3., 7.]])
other = np.array([[1., 3.], [10., 10.], [11., 11.]])
print(normalize(x, axis=0)[0], normalize(other, axis=0)[0])
print(normalize(x, axis=1)[0], normalize(other, axis=1)[0])
~~~

第一行的输入始终是 \((1,3)\)。只换同批其余样本，使用当前批次统计量的 BatchNorm 会把第一行的输出从约 \((-1.225,-1.225)\) 改为 \((-1.408,-1.405)\)，LayerNorm 的结果仍约为 \((-1,1)\)。此代码演示统计轴，BatchNorm 的运行统计量需在训练时另外维护。前面的 XOR 实验使用逐样本 SGD，网络里未加入归一化层。

## 九、实验复现

运行环境为 Apple Silicon Mac 的 CPU，Python 3.12.16、NumPy 2.5.5 和 Matplotlib 3.11.2。下载 [neural_network.py](neural_network.py) 与 [绘图样式](blog-figures.mplstyle) 到同一目录，执行：

~~~bash
python neural_network.py
~~~

脚本用固定随机种子初始化权重和打乱样本，核对增广矩阵、XOR 分隔平面与反向传播的梯度，并输出训练和归一化结果。四张数值实验图写入脚本所在目录。
