
# 哮喘论文

面向气道上皮、环境暴露与哮喘免疫的每周检索工具。优先查 Europe PMC，遇到接口错误时改查 PubMed（回退模式不含预印本），按专家与主题双线召回，按 DOI/PMID 去重。按主题匹配排序，给出可追查链接、身份核验程度、摘要可用性和精读问题。**不自动把摘要变成因果结论，也不把候选文献当成人工周报。** 默认不需 API 密钥，不读取 Zotero 条目来检索，不上传本地资料。

## 本地 CLI

Python 3.10+；CLI 无第三方依赖。解压或克隆后进入项目目录：

    python3 radar.py --days 14 --limit 5
    python3 radar.py --out reports/week.md --ris reports/week.ris --state reports/seen.json

带状态文件的模式只标记已成功写出的论文。用于定时任务时给报告使用日期文件名，状态文件保持固定；调试时不传状态，避免消耗未读队列。索引日期窗口比出版窗口多 7 天，能补捉延迟入库；旧文也可能因此出现，请读首发日期。数据源失败会返回非零退出码，不覆盖已有报告。未看到摘要时明确标为仅元数据。署名只匹配姓名而没有 ORCID/机构支持的记录，需要人工确认。

## 本地 MCP 和 Zotero

    uv venv --python 3.12
    uv pip install -r requirements-mcp.txt
    .venv/bin/python test_mcp_stdio.py

把以下入口添加到支持 stdio 的本地 MCP 客户端（以 Codex TOML 为例；换成自己的绝对路径）：

    [mcp_servers.airway_paper_radar]
    command = "/absolute/path/to/airway-paper-radar/.venv/bin/python"
    args = ["/absolute/path/to/airway-paper-radar/mcp_server.py"]

重启客户端后调用 radar_status 测握手，zotero_status 测 Zotero 本地接口，airway_paper_candidates 取筛选结果。Zotero 需在与 MCP 进程**同一台电脑**上运行，并在「设置 → 高级」允许其它应用访问 Zotero 本地接口；也可先运行 python3 radar.py --zotero。接口测试只发 GET，只返回连接结论，不显示馆藏，也不写入。需要收藏时，把 week.ris 用 Zotero 的「文件 → 导入」导入。不会自动把论文写入 Zotero。详见 [官方本地 API 文档](https://www.zotero.org/support/dev/web_api/v3/local_api)。

## Docker 与每周部署

    docker build -t airway-paper-radar .
    docker run --rm airway-paper-radar --days 14 --limit 5

选择常开的主机和 Asia/Shanghai 时区。每周一 19:00 的 cron 示例（在系统时区已是上海时直接使用；Cronie 也可设 CRON_TZ）：

    0 19 * * 1 /bin/sh /absolute/path/to/airway-paper-radar/weekly.sh

脚本保存每周报告与 RIS，不发邮件，也不依赖 Zotero。需要容器持久写文件时把可写目录挂载到 /data；镜像默认 UID 10001，挂载目录须允许该 UID 写入。云容器不应连接桌面 Zotero 的端口。Dot 聊天周报是独立的阅读筛选任务，不依赖此程序或仓库部署。配置修改仅影响本工具。

## 第一批专家与阅读方向

| 专家 | 重点 |
|---|---|
| Martijn C. Nawijn | 气道上皮状态、单细胞和空间定位 |
| Teal S. Hallstrand | 人变应原挑战、上皮和先天免疫的串扰 |
| John V. Fahy | 人哮喘分型、2 型炎症与上皮功能 |
| Bart N. Lambrecht | 树突细胞、巨噬细胞和肺黏膜免疫 |
| Hirohito Kita | 上皮警报素、ILC2 和嗜酸性炎症 |

在 watchlist.json 中可替换或增删专家与主题。主题线单独关注污染物/AhR、细胞衰老与气道重塑，不要求作者在名单。参考 [Europe PMC REST API](https://europepmc.org/RestfulWebService)；检查优先级的一条实用准则：先判断研究能否区分细胞状态和细胞比例变化，再决定是否借鉴其读图或数据分析方法。

## 检查

    python3 -m unittest -v
    .venv/bin/python test_mcp_stdio.py
