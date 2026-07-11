# Echo Repository Instructions

## Version control

- Never create a commit or tag unless the user explicitly asks for it.
- Commit messages for releases must describe the implemented features, architecture changes, safety boundaries, tests, and known limitations. Do not use a version-only release message.

## Version development logs

When the user explicitly confirms that an Echo version is finished and gives its version number, the final response must provide a detailed Markdown summary using these sections when applicable:

```markdown
## 本次目标
## 完成内容
## 关键决策
## 遇到的问题
## 验证结果
## 下一步
## 待确认
```

End that response with exactly one hidden marker:

```html
<!-- ECHO_VERSION_COMPLETE: vX.Y.Z -->
```

Only emit this marker for an explicitly completed version. Do not emit it for ordinary implementation turns, planning, partial progress, test runs, or tentative version discussions. The repository Stop hook uses the marker to create a development log under `D:\develop\ObsidianAgentVault\wiki\projects\Echo\dev-log`.

The release summary must not contain API keys, tokens, passwords, authorization headers, or complete sensitive configuration values.
