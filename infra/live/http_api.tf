# Public entry point: API Gateway HTTP API with rate limits, forwarding every route to the api Lambda.

resource "aws_apigatewayv2_api" "http" {
  name          = "trialsentinel"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {     # abuse protection for a public demo
    throttling_rate_limit  = 5 # requests per second
    throttling_burst_limit = 10
  }
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.http_api.arn
    format = jsonencode({
      requestId = "$context.requestId", ip = "$context.identity.sourceIp", route = "$context.routeKey"
      status    = "$context.status", latencyMs = "$context.responseLatency"
    })
  }
}

resource "aws_apigatewayv2_integration" "api" {
  count                  = local.deploy ? 1 : 0
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api[0].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "all" {
  count     = local.deploy ? 1 : 0
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "$default" # every path goes to FastAPI, which does its own routing
  target    = "integrations/${aws_apigatewayv2_integration.api[0].id}"
}

resource "aws_lambda_permission" "http_api" {
  count         = local.deploy ? 1 : 0
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api[0].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}
