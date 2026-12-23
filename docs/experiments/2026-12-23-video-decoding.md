# Video decoding on the Futro

Date: 2026-12-23. This is a short diagnostic, not a long-duration performance test.

## Observations

- During ORF 1 playback in Firefox, the user observed `intel-gpu-top` showing substantial Render/3D use and 0% Video engine use in a sample. This is consistent with GPU compositing and possibly software video decode, but a single sample does not prove which decoder Firefox used. A longer trace and Firefox media diagnostics are needed. The GPU power reading alone is not total system power.
- The host's `vainfo --display drm --device /dev/dri/renderD128` failed because the host Intel VA-API drivers were not installed. This host result alone does not establish what is available inside Firefox Snap: its connected Mesa runtime includes Intel `iHD` and `i965` drivers.
- Without installing system packages, Intel's VA-API driver and its dependency were downloaded and extracted into a temporary directory. With that driver explicitly selected, host `vainfo` initialized successfully and reported H.264, HEVC and VP9 decode profiles on the device.
- In a non-disruptive headless test, MPV played the public Sintel trailer with the temporary driver, `--vo=null --hwdec=vaapi-copy --hwdec-codecs=all --frames=120 --no-audio`, and logged `Using hardware decoding (vaapi-copy)`. This establishes that this unprotected H.264 test can use VA-API; it says nothing definitive about ORF's protected stream, browser hardware decoding, audio or sustained performance. The driver was not installed persistently.
- The agent could not independently sample `intel_gpu_top` as the unprivileged user because access to performance monitoring was denied. The user's observation is recorded above rather than represented as an agent measurement.

## Next steps

Compare unprotected and ORF playback in Firefox using its media diagnostics and longer measurements, including codec, dropped frames, CPU use and the GPU Video engine. Test any Firefox or driver changes separately and reversibly. Do not assume DRM playback supports the same decode path as unprotected MPV or that a successful VA-API capability query proves Firefox is using it.
