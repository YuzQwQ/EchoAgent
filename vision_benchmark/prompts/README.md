# Native prompt provenance

These are inference prompts only. They do not enable tool execution or change Echo permissions.

- `kv-ground-system.txt` retains `QWEN3VL_GROUNDING_SYSTEM_MESSAGE_TEXT.strip()` from [vocaela/kv-ground utils.py](https://github.com/vocaela/kv-ground/blob/04cf5309cadb311882edf52d2c7a1fa75611583f/utils.py), MIT license in `LICENSE.kv-ground`. Vanilla positive grounding prompt; the separate refusal prompt and zoom-in protocol are not used in this admission.
- `uitars-user.txt` retains the first user message from the [UI-TARS 1.5 single-image deployment example](https://github.com/bytedance/UI-TARS/blob/582f3a7ea5d285ee8ed9e2e84048d1ab01453c49/data/test_messages_single_image.json), replacing only its task with `{instruction}`. Apache-2.0 license in `LICENSE.uitars`. Preserve the consecutive user text / user image messages. The newer Doubao prompt in `codes/ui_tars/prompt.py` is not substituted for this 1.5 example.

KV maps relative coordinates with Python `round(width*x/1000)` from the pinned official parser. UI-TARS 1.5 uses Qwen2.5-VL absolute coordinates on the processed image, then the [official coordinate tutorial](https://github.com/bytedance/UI-TARS/blob/582f3a7ea5d285ee8ed9e2e84048d1ab01453c49/README_coordinates.md) uses `int(x/new_width*original_width)`. Our adapter uses measured processor grid dimensions with that mapping. It accepts one click proposal for this admission; other action types and multiple actions are rejected without evaluation or native dispatch.

The runtime records the prompt text, source revision, parser/message-builder code hashes and a combined protocol hash. The admission client requires identical protocol evidence before sending any image. All adapters reject coordinates mapping outside the actual image without clamping.
