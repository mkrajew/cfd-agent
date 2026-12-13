#!/usr/bin/env bash
# Build raport-cfd-agent-pl.pdf in this folder (pandoc + xelatex, fonts Libertinus).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
pandoc raport-pl.md --from markdown+pipe_tables+implicit_figures --pdf-engine=xelatex --number-sections -V lang=pl \
  -V papersize=a4 -V fontsize=11pt -V geometry:top=2cm,bottom=2cm,left=2cm,right=2cm \
  -V mainfont="Libertinus Serif" -V sansfont="Libertinus Sans" -V monofont="Libertinus Mono" -V mathfont="Libertinus Math" \
  -V header-includes='\usepackage{needspace}\usepackage{placeins}\usepackage{etoolbox}\AtBeginEnvironment{longtable}{\small}\usepackage{titling}\setlength{\droptitle}{-1.8cm}\predate{\begin{center}\vspace{-0.6cm}}\postdate{\par\end{center}\vspace{-0.3cm}}\usepackage{float}\floatplacement{figure}{!htbp}\usepackage[font=small,skip=4pt]{caption}\setlength{\LTcapwidth}{\textwidth}\renewcommand{\topfraction}{0.95}\renewcommand{\bottomfraction}{0.9}\renewcommand{\textfraction}{0.05}\renewcommand{\floatpagefraction}{0.75}\setcounter{topnumber}{3}\setcounter{totalnumber}{4}' \
  -o raport-cfd-agent-pl.pdf
