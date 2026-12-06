# three.js bundle

`three-bundle.js` is [three.js](https://threejs.org/) 0.187.0 (MIT) with the STL loader, the CSS3D renderer and
the crease-normals helper, bundled so the dashboard runs offline on the Pi. It exposes `window.ClioThree`.

Rebuild after changing `entry.js`:

```sh
npm install three esbuild
npx esbuild entry.js --bundle --minify --format=iife --global-name=ClioThree --outfile=three-bundle.js
```
