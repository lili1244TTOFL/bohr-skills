# 示例输入（原文件转存为 Markdown）

平台只接受 .md/.py/.json/.yaml/.txt，下列内容原为独立文件，现转为代码块保存。

## broken.tex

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

