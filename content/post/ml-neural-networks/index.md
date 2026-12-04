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
z=Wx+b.
\]

\(W\) 有 \(m\) 行、\(d\) 列。每一行用于计算对应的一个输出，每个输出都可以使用全部输入特征，这就是「全连接」的含义。\(Wx+b\) 是仿射变换，若 \(b=0\)，才是线性变换。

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

因此，继续增加仿射层，模型仍只有一次仿射变换的表达能力。二分类时，若两个类别的得分都是输入的仿射函数，比较两个得分等价于判断其差的符号，二维决策边界至多是一条直线。

XOR 的输入是 \((0,0),(0,1),(1,0),(1,1)\)。两个坐标相同时类别为 \(0\)，不同时为 \(1\)。两类各自连接起来的线段在正方形中心相交，因而找不到一条直线将两类完全分开。

![左图是二维 XOR 数据，右图将样本映射到三维后用一个平面分开两类](xor-feature-map.svg)

构造特征映射 \(u=(x_1,x_2,x_1x_2)\)。映射后的四点代入 \(s=u_1+u_2-2u_3\)，输入的两个坐标相等时得分为 \(0\)，不等时得分为 \(1\)，所以平面 \(s=0.5\) 可以分开两个类别。左图说明原坐标中的限制，右图展示变换后的分隔方式。新增的乘积项改变了样本的表示，单纯增加维数并不能保证线性可分。

神经网络可以用可学习的权重和非线性激活构造特征。本文选用 ReLU，即 \(\phi(z)=\max(0,z)\)。把它插在两个仿射层之间，整个模型就具有非线性的表达能力。

用两个 ReLU 单元就能手算一个 XOR 分类器。先令 \(s=x_1+x_2\)，再计算两个隐藏特征和正、负类的得分差。

\[
h_1=\operatorname{ReLU}(s),\qquad
h_2=\operatorname{ReLU}(s-1),\qquad
r=h_1-2h_2-\tfrac12.
\]

| 输入 \((x_1,x_2)\) | 两个隐藏特征 \((h_1,h_2)\) | 得分差 \(r\) | 预测类别 |
| --- | --- | ---: | ---: |
| \((0,0)\) | \((0,0)\) | \(-0.5\) | 0 |
| \((0,1)\) | \((1,0)\) | \(0.5\) | 1 |
| \((1,0)\) | \((1,0)\) | \(0.5\) | 1 |
| \((1,1)\) | \((2,1)\) | \(-0.5\) | 0 |

令负类得分为 \(0\)、正类得分为 \(r\)，选择得分较高的类别即可分对四个点。第二个隐藏单元只有在 \(s\) 大于 \(1\) 时才产生正输出，因此最后一层可以把 \((1,1)\) 的得分拉回阈值以下。这个例子中的权重由我们指定。接下来的实验会从随机权重出发，让 SGD 学习一个同样能分开四点的网络。

## 四、用 NumPy 实现三层网络

### 4.1 前向传播与损失

按输入层、隐藏层和输出层计，本文使用 \(2\to4\to2\) 网络。隐藏层使用 ReLU，输出层为负类（类别 \(0\)）和正类（类别 \(1\)）各产生一个 logit。训练时将输出矩阵 \(Z_2\) 直接交给 softmax 交叉熵。

\[
Z_1=XW_1^\mathsf T+b_1,\qquad
H=\operatorname{ReLU}(Z_1),\qquad
Z_2=HW_2^\mathsf T+b_2
\]

对 \(N\) 个样本，\(X\)、\(H\)、\(Z_2\) 的形状依次为 \((N,2)\)、\((N,4)\)、\((N,2)\)，两组权重的形状分别为 \((4,2)\) 和 \((2,4)\)。扩展到 \(C\) 个互斥类别时，输出层改为 \(C\) 个 logit，损失与反向传播的计算方式相同。

对单个样本，记 \(\boldsymbol z\) 为 logit 列向量，\(\boldsymbol y\) 为独热标签列向量。交叉熵取真实类别的负对数概率。将 \(\boldsymbol p=\operatorname{softmax}(\boldsymbol z)\) 代入，得到直接以 logits 表示的损失。

\[
\ell(\boldsymbol z,\boldsymbol y)
=\log\bigl(\mathbf 1^\mathsf T\exp(\boldsymbol z)\bigr)
-\boldsymbol y^\mathsf T\boldsymbol z
\]

这里的指数运算逐元素进行，\(\mathbf 1\) 为与类别数等长的全一列向量。对批次中的每个样本按行计算，得到损失向量 \(\boldsymbol\ell\)，批次损失为 \(L=\operatorname{mean}(\boldsymbol\ell)\)。

代码先对每行 logits 减去该行最大值，再计算对数概率。标签用整数类别编号存储，直接取每行对应类别的负对数概率。Softmax 保持各类别得分的顺序，因此最大概率与最大 logit 指向同一类别。

### 4.2 梯度记号与链式法则

对列向量到列向量的映射 \(y=f(x)\)，本文采用分母布局，记 \(D_x y=\partial y/\partial x\)。矩阵的行对应输入，列对应输出，因此 \(dy=(D_x y)^\mathsf T dx\)。若 \(L\) 为标量损失，链式法则为

\[
\nabla_x L=(D_x y)\nabla_y L
\]

对批量矩阵 \(A\)，用 \(dL=\langle\nabla_A L,dA\rangle_F\) 读出与 \(A\) 同形状的梯度。这里的 Frobenius 内积将两个矩阵逐元素相乘再求和。

每种运算用一个类实现。`forward` 计算输出，并保存当前批次反向传播需要的值。`backward` 用这些值计算损失对运算输入的梯度，再将梯度传给上一层。有参数的仿射层还会保存权重与偏置的梯度。

### 4.3 Softmax 交叉熵的反向计算

对单个样本，第一项 \(\log(\mathbf 1^\mathsf T\exp(\boldsymbol z))\) 的梯度是 \(\operatorname{softmax}(\boldsymbol z)\)，因为求导后分子为逐元素指数，分母为这些指数的和。第二项 \(-\boldsymbol y^\mathsf T\boldsymbol z\) 的梯度是 \(-\boldsymbol y\)。因此

\[
\nabla_{\boldsymbol z}\ell=\boldsymbol p-\boldsymbol y
\]

记 \(P\) 为对 \(Z_2\) 逐行做 softmax 得到的概率矩阵，\(Y\) 为各样本的独热标签按行组成的矩阵，两者都与 \(Z_2\) 同形状。计入批次平均后，传给输出层的梯度为

\[
G_2=\nabla_{Z_2}L=\frac{P-Y}{N}
\]

`SoftmaxWithLoss.forward` 从 logits 计算批次损失，并缓存概率和类别编号。反向计算时，逐行在真实类别的位置减 \(1\)，等价于减去独热标签矩阵。

~~~python
def log_softmax(z):
    shifted = z - z.max(axis=1, keepdims=True)
    return shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))


class SoftmaxWithLoss:
    def __init__(self):
        self.p = None
        self.y = None

    def forward(self, z, y):
        log_p = log_softmax(z)
        self.p = np.exp(log_p)
        self.y = y
        return -log_p[np.arange(len(y)), y].mean()

    def backward(self):
        grad = self.p.copy()
        grad[np.arange(len(self.y)), self.y] -= 1
        return grad / len(self.y)
~~~

### 4.4 仿射变换的反向计算

两层仿射变换各自持有一个 `Affine` 实例，分别保存参数和前向输入。以 \(A\) 表示这一层的输入，输出为 \(Z=AW^\mathsf T+\mathbf 1_N b^\mathsf T\)。其中 \(\mathbf 1_N\) 是长度为 \(N\) 的全一列向量，使同一个偏置加到每个样本上。对前向式求微分，得到

\[
dZ=dA\,W^\mathsf T+A\,dW^\mathsf T+\mathbf 1_N\,db^\mathsf T
\]

设传入的梯度为 \(G=\nabla_Z L\)。把上式代入 \(dL=\langle G,dZ\rangle_F\)，从 \(dA\)、\(dW\) 和 \(db\) 三项分别读出梯度。例如，权重项可写为 \(\langle G,A\,dW^\mathsf T\rangle_F=\langle G^\mathsf T A,dW\rangle_F\)。

\[
\nabla_A L=GW,\qquad
\nabla_W L=G^\mathsf T A,\qquad
\nabla_b L=G^\mathsf T\mathbf 1_N
\]

偏置梯度沿样本轴求和。`backward` 把参数梯度保存到 `dw` 和 `db`，并返回输入梯度。

~~~python
class Affine:
    def __init__(self, w, b):
        self.w = w
        self.b = b
        self.x = None
        self.dw = None
        self.db = None

    def forward(self, x):
        self.x = x
        return x @ self.w.T + self.b

    def backward(self, dout):
        self.dw = dout.T @ self.x
        self.db = dout.sum(axis=0)
        return dout @ self.w
~~~

### 4.5 ReLU 的反向计算

令 \(R\) 为 ReLU 的逐元素导数。正输入处取 \(1\)，负输入处取 \(0\)，实现中在不可导的零点也取 \(0\)。由局部微分 \(dH=R\odot dZ_1\) 可知，将收到的梯度与 \(R\) 逐元素相乘，就得到激活前的梯度。

\[
G_1=\nabla_{Z_1} L=\nabla_H L\odot R
\]

`ReLU.forward` 保存正输入的位置。`backward` 用这个布尔掩码生成新的梯度数组。

~~~python
class ReLU:
    def __init__(self):
        self.mask = None

    def forward(self, x):
        self.mask = x > 0
        return np.maximum(0, x)

    def backward(self, dout):
        return dout * self.mask
~~~

### 4.6 组装网络

网络按顺序调用各层的 `forward` 得到 logits。预测时，`predict_proba` 对每个样本的 logits 沿类别轴应用 softmax。训练时，`gradients` 先调用 `loss` 计算当前批次的损失并保存前向值，再从损失层开始，按相反顺序调用各层的 `backward`。

~~~python
class Network:
    def __init__(self, params, nonlinear=True):
        w1, b1, w2, b2 = params
        self.affine1 = Affine(w1, b1)
        self.affine2 = Affine(w2, b2)
        self.layers = [self.affine1]
        if nonlinear:
            self.layers.append(ReLU())
        self.layers.append(self.affine2)
        self.output = SoftmaxWithLoss()

    def forward(self, x):
        for layer in self.layers:
            x = layer.forward(x)
        return x

    def predict_proba(self, x):
        return np.exp(log_softmax(self.forward(x)))

    def loss(self, x, y):
        return self.output.forward(self.forward(x), y)

    def gradients(self, x, y):
        self.loss(x, y)
        dout = self.output.backward()
        for layer in reversed(self.layers):
            dout = layer.backward(dout)
        return self.affine1.dw, self.affine1.db, self.affine2.dw, self.affine2.db
~~~

每个层实例的缓存对应最近一次前向传播，因此每批数据先做前向计算，再使用这批数据的缓存反向传播。完整脚本在避开 ReLU 折点的初始化处，用中心有限差分核对各参数的梯度。

## 五、用 SGD 拟合 XOR

每轮随机排列四个样本，每次用一个样本计算梯度并更新参数。学习率为 \(0.05\)，训练 \(3000\) 轮。两个模型使用相同的初始权重和样本顺序。对照模型设置 `nonlinear=False`，省去 ReLU 层，此时 \(H=Z_1\)。

~~~python
network = Network(params)
for _ in range(3000):
    for i in rng.permutation(len(X)):
        grads = network.gradients(X[i:i + 1], Y[i:i + 1])
        for param, grad in zip(params, grads):
            param -= 0.05 * grad
~~~

| 隐藏层 | 最终平均交叉熵 | 正确分类数 |
| --- | ---: | ---: |
| 仅仿射变换 | 0.693151 | 2/4 |
| ReLU | 0.001609 | 4/4 |

![两种模型的分类区域和训练损失。带 ReLU 的模型在四个点上均预测正确](xor-training.svg)

蓝、绿背景分别表示预测为类别 \(0\) 和 \(1\) 的区域，圆点和方点表示真实类别。仅仿射的模型把四个点都判为类别 \(1\)，因此分对两个点。带 ReLU 的模型将对角线上的两个 \(0\) 类样本划入同一片区域，两个 \(1\) 类样本落在其两侧。右图是每轮结束后在四个点上计算的平均交叉熵。这四个点检验的是模型对训练数据的拟合能力。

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

Softmax 将一组互斥类别的得分转成概率。记整个得分向量为 \(\boldsymbol z\)，最大得分为 \(m=\max(\boldsymbol z)\)。先计算逐元素指数向量 \(\boldsymbol a\)，再除以所有分量之和：

\[
\boldsymbol a=\exp(\boldsymbol z-m\mathbf 1),
\qquad
\boldsymbol p=\frac{\boldsymbol a}{\mathbf 1^\mathsf T\boldsymbol a}.
\]

分子和分母同乘常数不会改变结果。减去 \(m\) 可以避免大的正数取指数时溢出。得分 \((\ln2,\ln3,\ln5)\) 对应概率 \((0.2,0.3,0.5)\)，若真实类别为第二类，交叉熵就是 \(-\ln0.3\)。这里的归一化发生在同一个样本的类别轴上。

## 七、残差连接

残差块将输出写为 \(y=x+F(x)\)。输入 \(x\) 经恒等支路传到加法节点，\(F(x)\) 经变换支路传到同一节点。如果形状不同，可以用投影 \(P(x)\) 对齐，得到 \(y=P(x)+F(x)\)。

![输入分成恒等支路和变换支路，两条支路在加法节点合并](residual-block.svg)

上支路直接传递输入，下支路学习改变量。若 \(F(x)=0\)，块就实现恒等映射。在恒等支路的情形，设 \(g=\nabla_y L\)，\(D_x F\) 是 \(F\) 对输入的分母布局雅可比矩阵，则

\[
\nabla_x L=(I+D_x F)g=g+(D_x F)g.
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
