---
title: "深度学习（五）：Transformer 解码器"
slug: transformer-decoder
date: "2026-12-06T01:21:51+08:00"
draft: false
description: "从原版解码器的两类注意力走到 decoder-only，核对因果性、交叉注意力和逐词元生成。"
categories:
    - 深度学习
tags:
    - Transformer
    - PyTorch
---

[Transformer 编码器](/p/transformer-encoder/)在看到整个输入后，为每个源位置生成一条表示。解码器要解决的是另一个问题：只给已经生成的目标前缀，怎样预测下一个词元？本篇先把原版解码器里的两种注意力分开，再组装仅解码器模型，核对训练和生成时的输入输出。

## 一、原版解码器的两类注意力

设目标前缀嵌入后的矩阵是 \(X\)，编码器输出是 \(H_{\mathrm{src}}\)。两者可以有不同的行数。目标序列长度记为 \(T\)，源序列长度记为 \(S\)。

![目标前缀先走因果自注意力，再从编码器的输出读取键和值，经过前馈层后投影成 logits](decoder-sources.svg)

图中的蓝色箭头是目标序列的前向路径。绿色箭头表示每一层交叉注意力可读取的源序列表示。投影到词表发生在整个解码器堆栈完成之后。

### 1.1 因果自注意力

第一步的 \(Q,K,V\) 都来自目标序列。与编码器不同，位置 \(i\) 的查询只读取目标中截至位置 \(i\) 的键和值。因此分数矩阵的形状是 \(T\times T\)，softmax 前屏蔽严格上三角。即使训练时整段目标序列可以放进一个矩阵，每行也只能从允许的前缀获取信息。

### 1.2 交叉注意力

第二步的查询来自上一子层得到的目标表示 \(U\)，键和值来自编码器的输出。

\[
Q=UW_Q,\qquad K=H_{\mathrm{src}}W_K,\qquad V=H_{\mathrm{src}}W_V
\]

打分矩阵的形状是 \(T\times S\)。每行先在可见的源位置上归一化，再用权重汇总源端的值。源序列已经完整给出，交叉注意力可以访问任意有效源位置。若源序列有填充，仍需用填充掩码屏蔽对应的键。若同一个解码器层需要反复为同一源序列生成词元，源端键和值也可以预先投影并复用。[Transformer 原论文](https://arxiv.org/html/1706.03762#S3.SS2.SSS3)

## 二、从解码器层到 decoder-only

原版解码器层依次使用目标端自注意力、交叉注意力和逐位置前馈网络。每个子层后都有残差相加和 LayerNorm。脚本保留这个 Post-Norm 顺序，让两种配置可以使用同一段代码。下面的 `causal` 是一个布尔矩阵，按这里的 PyTorch 接口约定，`True` 对应屏蔽位置。

~~~python
class DecoderLayer(nn.Module):
    def __init__(self, cross_attention=False):
        super().__init__()
        self.self_attention = nn.MultiheadAttention(WIDTH, 3, batch_first=True)
        self.norm_self = nn.LayerNorm(WIDTH)
        self.cross_attention = None
        if cross_attention:
            self.cross_attention = nn.MultiheadAttention(WIDTH, 3, batch_first=True)
            self.norm_cross = nn.LayerNorm(WIDTH)
        self.ffn = nn.Sequential(nn.Linear(WIDTH, 48), nn.ReLU(), nn.Linear(48, WIDTH))
        self.norm_ffn = nn.LayerNorm(WIDTH)

    def forward(self, x, causal, memory=None, source_padding=None):
        update, _ = self.self_attention(x, x, x, attn_mask=causal, need_weights=False)
        x = self.norm_self(x + update)
        if self.cross_attention is not None:
            update, _ = self.cross_attention(
                x, memory, memory, key_padding_mask=source_padding, need_weights=False
            )
            x = self.norm_cross(x + update)
        return self.norm_ffn(x + self.ffn(x))
~~~

如果要在给定源序列的条件下生成目标，例如翻译，交叉注意力能让解码器直接检索源位置。仅解码器模型把条件和待生成内容放进同一条序列，统一沿因果自注意力读前文。这样只保留一条堆叠路径，但长条件和生成词元共享同一个上下文窗口。

## 三、训练时对齐标签，生成时追加词元

假设序列是 `a b FIRST a EOS`。训练时，把前四个词元作为输入，把后四个作为标签。位置 \(i\) 的 logits 对应输入位置 \(i\) 之后的那个词元。解码器可以看到当前输入词元，因为它要预测的是下一项。

![训练对齐示意图中输入为 a、b、FIRST、a，标签整体向左移一位，右图为训练损失曲线](decoder-training.svg)

左图绿色的两项是本实验计入交叉熵的标签。前两项是构造任务时提供的条件。本例只监督指令之后的答案与结束标记，因此图中灰色位置无损失。实际逐词元语言建模可以对全部有效的下一词元位置计算损失。

生成时先给前缀 `a b FIRST`，取最后一个位置的 logits，选一个词元追加到末尾，再预测下一项。实验使用贪心选择。训练可以在一个前向中计算所有位置，生成则需要等待上一步选出的词元。脚本为便于核对，每步在完整前缀上重算。缓存历史键和值是推理实现里的另一层优化。

## 四、验证解码器的行为

### 4.1 检查因果掩码和交叉注意力

先在带交叉注意力的两层解码器上，用固定权重和三行合成编码器表示测试可见范围。目标长度为四，源长度为三，源端最后一个位置设置为填充。

| 只改变一处输入 | 比较的输出 | 最大绝对差 |
| --- | --- | ---: |
| 改目标的最后一个词元 | 目标前缀三个位置的 logits | 0 |
| 改一个可见的源位置 | 整段目标 logits | 0.219 |
| 改一个被掩码的源位置 | 整段目标 logits | 0 |

第一项对应目标端因果性。后两项核对交叉注意力确实读取可见源位置，并遵守源端填充掩码。表中的差值是这次固定权重的测量。

### 4.2 训练短序列生成

从六个符号中取两个不同的符号 \(a,b\)。对每组构造两条序列，一条要求输出第一个符号，另一条要求输出第二个符号，两条都以结束标记收尾。留出 \(a+b\) 能被 \(3\) 整除的有序对及其两种指令，得到训练集 \(40\) 条、测试集 \(20\) 条。

仅解码器模型使用两层、三个注意力头，宽度 \(24\)，前馈内部宽度 \(48\)。使用 AdamW、学习率 \(0.004\)，对训练集更新 \(220\) 次。从前三个词元开始生成两步，答案和结束标记都正确才记为成功。本次运行训练集为 \(40/40\)，测试集为 \(20/20\)。这个实验检查了对未见过的符号组合的复制行为。

下载 [decoder.py](decoder.py) 到单独目录运行。运行环境为 Apple Silicon Mac，Python 3.12.16、PyTorch 2.15.0 和 Matplotlib 3.11.2。

~~~bash
python decoder.py
~~~

下一篇从同一个仅解码器块出发，查看[现代 LLM 的 Transformer 架构](/p/transformer-modern-llm/)怎样组合 Pre-Norm、SwiGLU 和 MoE。
