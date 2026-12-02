# Documentation language policy

**English** · [简体中文](LANGUAGE_POLICY.zh-CN.md)

- Maintain the root project README and its quick start in English, Simplified Chinese, Japanese, Brazilian Portuguese, French, and Russian. These are entry points, not six separate reference manuals.
- Maintain technical guides, references, and human-facing release notes in English and Simplified Chinese. The [translation map](translation-map.json) records the canonical page and its companion. A companion can be a faithful translation or, for release history, a labeled English digest that links to the detailed original.
- Preserve canonical filenames and existing anchors where possible. Keep commands, paths, environment variables, identifiers, schemas, and risk boundaries synchronized; translate explanatory prose and examples without changing semantics.
- Canonical SOP files live in [the SOP directory](../sops/README.md), and canonical evaluation contracts live under [the eval harness](../../evals/README.en.md). Human translations stay outside the directories used for discovery. Do not run localized SOP copies as canonical instructions.
- When behavior changes, update the canonical page and its companion in the same pull request. Add a new page to the translation map, link it from the relevant index, and run the [documentation checks](../../CONTRIBUTING.md#before-you-submit).

[English documentation index](../README.md) · [简体中文文档目录](../README.zh-CN.md)
