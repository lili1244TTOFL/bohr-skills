# 示例输入（原文件转存为 Markdown）

平台只接受 `.md/.py/.json/.yaml/.txt`，下列内容原为独立文件，现转为代码块保存。三个样例：单文件稿、文献库、破损工程（用来验 T 码会响）。

## paper.tex（单文件示例稿）

```latex
\documentclass{article}
\title{A Minimal Demo Manuscript}
\author{Demo Author}
\begin{document}
\maketitle
\begin{abstract}
A ten-line demo source used only to show the interface.
\end{abstract}
\subsection{Intro}
We cite \cite{smith2018} and \ref{fig:one} and \ref{fig:missing}.
\begin{figure}
\includegraphics{missing.png}
\end{figure}
\label{fig:one}
\label{fig:one}
\end{document}
```

## refs.bib（文献库）

```bibtex
@article{smith2018,
  title   = {Sleep and Memory Consolidation},
  author  = {Smith, John and Doe, Jane},
  journal = {Journal of Demo Studies},
  year    = {2018},
  volume  = {12},
  number  = {3},
  pages   = {101--118}
}

@book{unused2020,
  title     = {An Uncited Reference Kept On Purpose},
  author    = {Doe, Jane},
  publisher = {Demo Press},
  year      = {2020}
}
```

## broken.tex（破损工程，验收检查器）

故意留了五处：`\section` 花括号不闭合、`\ref{missing-label}` 指向不存在的 label、`\cite{nokey}` 无文献库、`\input{sections/method}` 文件不存在、行内公式 `$` 不闭合。

```latex
\documentclass{article}
\begin{document}
\section{Intro
This is a deliberately broken sample used to check that the T codes fire.
It has an unclosed brace {here and a \ref{missing-label} to a nonexistent label.
It also cites \cite{nokey} but the document has no bibliography command.
It inputs \input{sections/method} which does not exist.
Math is unclosed: $x + y
\end{document}
```
