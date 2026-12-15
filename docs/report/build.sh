#!/usr/bin/env bash
# Build docs/report/cfd-agent-report.pdf from docs/report/report.md (pandoc + xelatex).
# Run from anywhere in Git Bash:  bash docs/report/build.sh
# Optional: bash docs/report/build.sh <input.md> <output.pdf>  (paths relative to docs/report/);
# BIB=<file.bib> overrides the bibliography (default references.bib).
# Fonts: Libertinus (installed with MiKTeX package libertinus-fonts); override with
# MAINFONT, SANSFONT, MONOFONT, MATHFONT. Figures are referred to as figures/fig_<name>.pdf.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
IN="${1:-report.md}"
OUT="${2:-cfd-agent-report.pdf}"
BIB="${BIB:-references.bib}"

pandoc "$IN" \
  --from markdown+pipe_tables+tex_math_dollars+implicit_figures \
  --pdf-engine=xelatex \
  --citeproc \
  --bibliography "$BIB" \
  --number-sections \
  --toc \
  --resource-path="." \
  -V papersize=a4 \
  -V fontsize=11pt \
  -V geometry:margin=2cm \
  -V colorlinks=true \
  -V linkcolor=NavyBlue \
  -V citecolor=NavyBlue \
  -V urlcolor=NavyBlue \
  -V mainfont="${MAINFONT:-Libertinus Serif}" \
  -V sansfont="${SANSFONT:-Libertinus Sans}" \
  -V monofont="${MONOFONT:-Libertinus Mono}" \
  -V mathfont="${MATHFONT:-Libertinus Math}" \
  -V header-includes='\usepackage{booktabs}\usepackage{longtable}\usepackage{needspace}\usepackage{etoolbox}\AtBeginEnvironment{longtable}{\small}\usepackage{float}\floatplacement{figure}{!htbp}\usepackage[font=small,skip=4pt]{caption}\setlength{\LTcapwidth}{\textwidth}\renewcommand{\topfraction}{0.95}\renewcommand{\bottomfraction}{0.9}\renewcommand{\textfraction}{0.05}\renewcommand{\floatpagefraction}{0.75}\setcounter{topnumber}{3}\setcounter{totalnumber}{4}\let\oldtoc\tableofcontents\renewcommand{\tableofcontents}{\clearpage\oldtoc\clearpage}' \
  -o "$OUT"
echo "wrote $HERE/$OUT"
