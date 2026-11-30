# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、所属项目、取样钻孔、取样深度 |
| 送检受理单 | `handover_form` | 送检受理单 | 交接编号、所属项目、送检人、样品编号 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 批量送检与受理单

采样员把已装箱的土样按项目打成一张「送检受理单」（箱单）批量提交，
试验室按同一张单核对待收、可收和需下一次交接的样品：

- 箱单只接收与单据 `所属项目` 相同、且已完成取样登记（状态为「已取样」）的土样；
  不同项目的同编号土样会按项目隔开，绝不混入同一张单。
- 每支样品由「所属项目 + 样品编号」定位；同一土样不得同时处在两张有效受理单里。
  重复进箱时，受理结果会给出 `已在其他受理单`（单号与状态）、`待下次交接` 及原因。
- 一张受理单只有「待受理 / 已受理」两种有效状态；撤回后未签收样品可安排下一次交接。
- 提交接口 `POST /api/handover_form/handover` 以 `交接编号` 幂等：
  断线后重投同一编号返回原单，不会增发；`GET /api/handover_form/handover/{交接编号}`
  回查实际受理结果与已保存的收样范围。
- 试验室签收后把实际接收的土样写回 `本次收样范围` / `已受理样品`；
  未交付的样品保持「已取样」，仍可继续办理后续交接。
- 室内试验「开始试验」只对已被受理单签收的土样开放；未签收样品的开试验请求会被拒绝。

受理单接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/handover_form/handover` | 提交整张箱单（按交接编号幂等） |
| `GET` | `/api/handover_form/handover/{交接编号}` | 按编号回查受理结果与收样范围 |
| `POST` | `/api/handover_form/{id}/actions` | `受理签收` / `撤回受理单`，可带 `values.受理人` |

领域测试：`cd backend && .venv/bin/python -m unittest discover -s tests -v`

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
