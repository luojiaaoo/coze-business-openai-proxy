# coze-business-openai-proxy

扣子商业版model的OpenAI兼容协议转换代理

## 项目简介

本项目是一个轻量级的代理服务器，用于将扣子商业版模型的API请求转换为与OpenAI API兼容的格式。支持同步和流式请求，并提供完整的请求转发、头信息处理和工具调用格式转换功能。

## 功能特性

- OpenAI API 兼容性转换
- 支持同步和流式请求处理
- 自动工具调用（tool call）格式转换
- 完整的请求头信息处理
- 请求日志记录和性能监控
- 支持HTTP/2协议

## 安装要求

- Python 3.12+
- 以下Python包（可通过pip安装）：
  - fastapi
  - httpx[http2]
  - uvicorn
  - ascii-colors
  - 其他依赖项详见pyproject.toml

## 使用方法

1. 安装依赖：
   ```bash
   uv sync
   ```
   
2. 启动服务器：
   ```bash
   python main.py --port 9600
   ```

3. 配置环境变量（如需要）：
   - 修改 `re_url` 变量以指向目标API地址

4. 发送请求：
   - 将OpenAI API请求发送到代理服务器的对应端口
   - 代理会自动转发并转换响应格式

## API 说明

代理支持所有OpenAI兼容的API端点，自动转发到配置的目标URL。支持GET、POST、PUT、DELETE等HTTP方法。

流式响应会自动处理并转换工具调用格式，确保与OpenAI API的兼容性。

## 配置选项

- `--port`: 指定服务器端口（默认: 9600）
- `re_url`: 在main.py中修改目标API的基地址

## 许可证

请查看项目根目录下的LICENSE文件。
