# Tap de Homebrew de CuyCoders

```bash
brew install --cask 0sw2ld0/tap/alfalfacode   # la app de Mac de AlfalfaCode
brew install 0sw2ld0/tap/alfalfa              # la CLI `alfalfa`
```

Sólo Apple Silicon y macOS 14 (Sonoma) o posterior. En un Mac con Intel, instala AlfalfaCode con
`curl -fsSL https://alfalfacode.cuycoders.dev/instalar.sh | sh` o con el DMG `-intel` de la release.

- **alfalfacode** (cask): el DMG firmado y notarizado de la última release de
  [AlfalfaCode](https://github.com/yuntakit/AlfalfaCode). La app se actualiza sola
  (`auto_updates`), así que `brew upgrade` no la toca. Con `--greedy` Homebrew compara con
  la versión con que la instaló él, y si este tap va por detrás puede bajarla de versión.
- **alfalfa** (fórmula): la CLI, con el mismo motor que lleva la app (un Python propio con
  todas sus dependencias). Se instala desde un bottle hecho con ese motor tal cual, firmado
  por Apple; no compila nada. Se actualiza con `brew upgrade alfalfa`.

Tus sesiones y ajustes viven en `~/.alfalfa`; ni `brew uninstall` ni `--zap` los borran.

Estos archivos se generan en el repositorio de AlfalfaCode (`distribucion/homebrew`) y los
actualiza `distribucion/actualizar-tap.sh` con cada release; no los edites aquí.
