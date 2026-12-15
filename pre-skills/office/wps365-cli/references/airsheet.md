# 智能表格操作（`.ksheet`）

以下示例的 ID、列和文件名均为占位；先检查实际子命令 `--help`。示例采用授权用户身份。

## 定位、抽样、新建

```text
wps365-cli drive file search --keyword "报表标题" --page-size 5 --token-type delegated --timeout 15s
wps365-cli drive file get DRIVE_ID FILE_ID --token-type delegated --timeout 15s
wps365-cli airsheet worksheet list FILE_ID --token-type delegated --timeout 15s
wps365-cli airsheet data get FILE_ID SHEET_ID --row-from 0 --row-to 0 --col-from 0 --col-to 4 --token-type delegated --timeout 15s
wps365-cli airsheet file create --drive-id DRIVE_ID --parent-id PARENT_ID --name "报表｜样式试验版" --token-type delegated --timeout 30s
```

- 搜索结果 `data.items[].file` 含 `id`、`drive_id`、`link_id`、`link_url`、`name`、`size`。已知 `/l/<link_id>` 时精确比对短链 ID；仅搜索命中标题不能证明是同一文件。`drive file get` 实测文件字段直接放在 `data`，不是 `data.file`。
- `worksheet list` 返回 `data.sheets`，使用 `sheet_id`，不是 `index` 或显示名；`active_area` 给出有效区域。选区坐标从 0 开始，起止均包含。`data get` 返回 `data.range_data`；单元格常见字段 `row_from`、`col_from`、`cell_text`、`original_cell_value`、`num_format`、`is_cell_pic`。
- 仅在核对目标云盘后使用 `--parent-id 0` 写入该盘根目录；共享源文件所在目录不一定适合建试验表，优先使用用户指定目录或其个人办公目录。创建后立即核对返回的 ID，再独立获取文件元数据与试验表工作表。读取目标区域，确认可写而不会覆盖既有值。
- 复制样本时，不请求图像列，必要时分块读取并映射至连续目标列，保持原有行顺序；跳过图片单元格，不复制源公式，只复制显示文本或明确验证的原始数值。写入公式字段承载字面值时，对 `= + - @` 开头且不是已识别签名数值的文本使用文字转义，并读回确认。需要保留超长 ID、前导零、日期文本或链接属性时，先用单格验证类型；只复制文本不等于复制超链接属性。

## 写值、样式与验收

更新命令是 `wps365-cli airsheet data update FILE_ID SHEET_ID --range-data-body <JSON数组> --token-type delegated`。用 Python `json.dumps(..., ensure_ascii=False)` 配合 `subprocess.run` 参数列表（不经 Shell 重解析），分批发送并检查进程退出码与 JSON 业务码；不使用 Windows PowerShell 内嵌长 JSON。每个操作都带齐 **`row_from,row_to,col_from,col_to`**，即使只写一个格也令起止坐标相同。v0.3.6 帮助示例的 `row`/`col` 在实测中被接受但落到 A1，回读才发现；不要沿用。先单格验证坐标，再发批量。

```json
[
  {"row_from":0,"row_to":0,"col_from":2,"col_to":2,"op_type":"cell_operation_type_formula","formula":"GPU Duration (us)"},
  {"row_from":1,"row_to":20,"col_from":2,"col_to":2,"op_type":"cell_operation_type_format","xf":{"alc_h":3,"alc_v":1,"numfmt":"0.000","font":{"dy_height":200,"bls":true},"fill":{"type":1,"back":{"type":2,"value":4292735729,"tint":0},"fore":{"type":2,"value":4292735729,"tint":0}}}}
]
```

- 格式操作的 `xf` 使用 snake_case；`alc_h`: 1 左、2 中、3 右；`alc_v:1` 垂直居中；`wrap:true` 换行；`font.dy_height` 以 Twip 为单位（200 即 10pt）；颜色 `type:2` 使用不带引号的 ARGB 整数。优先选择不相互覆盖的格式范围。冻结窗格、调整列宽和条件格式不是这一命令已验证的能力，不要承诺未核实效果。
- 性能表可用深色表头、隔行底色、长名称换行、耗时列右对齐、按样本实际数值标记排名靠前的几行。静态着色不是会跟随数据更新的条件格式；显示三位小数不应改写原始精度。
- 写值与套样式最好分两阶段，每阶段后独立 `data get` 对照坐标和内容。对数值用十进制比较以排除显示格式变化；检查目标行列、ID 和可验证的 `num_format`。颜色/换行等视觉效果需要浏览器或用户打开验证。最后用 `drive file get` 取得真实 `link_url` 并检查 `shared`，不要用 `drive link open` 生成公共访问。
