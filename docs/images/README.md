# README figures

PNG renders of the report figures in `docs/report/figures/`, for the repository front page. After
changing a figure, regenerate its PNG from the repository root (`pdftoppm` and ImageMagick):

```bash
for f in pipeline outcomes cavity cylinder step; do
  pdftoppm -png -r 220 -singlefile docs/report/figures/fig_$f.pdf docs/images/$f
  magick docs/images/$f.png -strip -trim +repage -bordercolor white -border 20 docs/images/$f.png
done
```
