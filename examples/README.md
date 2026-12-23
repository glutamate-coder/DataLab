# DataLab 的两个入门示例

工作台准备好后，在首页「真实分析示例」里点选一个项目。**查看已保存的步骤、表格和图表可以离线完成，无需 API 密钥。** 首次打开时，工作台会创建一份可编辑的本机副本。再次打开会沿用你的修改。请保留本目录中的 ZIP 文件，无需手动解压。

## 先看「企鹅体重比较」

用一个步骤练习读懂分组统计。打开 `penguins.zip` 对应的示例后，点「查看结果」，对照表格中的有效样本数和平均体重。

| 物种 | 体重有效记录数 | 平均体重（克） |
| --- | ---: | ---: |
| Adelie | 151 | 3,700.7 |
| Chinstrap | 68 | 3,733.1 |
| Gentoo | 123 | 5,076.0 |

**为什么三行合计只有 342 条？** 左侧点 `penguins.csv`，在「字段概览」中查看 `body_mass_g` 的缺失数。原表有 344 条记录，其中 2 条缺少体重。只要物种和体重都有记录，即使其他字段为空，也可以参加这次比较。

## 再看「纽约航班延误」

用 `flights.zip` 练习核对两张表的关联结果。按左侧「分析历史」逐步查看。

1. 在「检查缺失」中找到 `arr_delay`。它记录到达延误分钟数，负数表示提前到达。
2. 在「匹配航司」中核对 `carrier`。用航司代码将 `flights.csv` 与 `airlines.csv` 关联后，航班记录仍有 336,776 条，全部匹配到航司名称。
3. 点「查看结果」，将图中的航司均值和有效航班数一起看。剔除 9,430 条到达延误缺失的记录后，327,346 条有效记录平均晚到约 6.90 分钟。不同航司的航线构成和缺失比例不同，仅凭这张图无法判断服务质量。

两个示例都可以从顶栏「实测记录」查看结果复核、探索建议和原始问题。这里显示的是制作示例时保存的记录。自行发起新的 AI 分析需配置模型，服务商可能收费。

## 数据来源与许可

DataLab 应用代码采用 [MIT 许可](../LICENSE)。以下两组示例数据的上游项目均标注 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)，允许复制、修改和再分发，包括商业使用。用于研究或发表时，建议引用相应数据集和原始研究。

- **企鹅**　Kristen Gorman 与 Palmer Station Antarctica LTER 采集了 2007 至 2009 年的观测数据。示例使用 Horst、Hill 与 Gorman 整理的 [palmerpenguins](https://allisonhorst.github.io/palmerpenguins/#license) 简化表。可查阅[字段及原始数据引用](https://allisonhorst.github.io/palmerpenguins/reference/penguins.html)、[原始研究](https://doi.org/10.1371/journal.pone.0090081)和 [penguins.csv](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/main/inst/extdata/penguins.csv)。
- **航班**　美国交通统计局提供 2013 年纽约三座机场的航班数据，Hadley Wickham 整理为 [nycflights13](https://nycflights13.tidyverse.org/#license)。可查阅[航班字段](https://nycflights13.tidyverse.org/reference/flights.html)和[航司字段](https://nycflights13.tidyverse.org/reference/airlines.html)。示例使用 Rdatasets 提供的 [flights.csv](https://vincentarelbundock.github.io/Rdatasets/csv/nycflights13/flights.csv) 与 [airlines.csv](https://vincentarelbundock.github.io/Rdatasets/csv/nycflights13/airlines.csv)。

打包前使用 pandas 读入三份 CSV，移除 Rdatasets 附加的 `rownames` 行号列，保存时不写入索引。数据行数保持不变，缺失值和部分数值的文本表示可能与下载文件不同。
