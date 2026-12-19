terraform {
  required_version = ">=1.11"
  required_providers {
    aws = { source = "hashicorp/aws", version = "5.94.1" }
  }
}
variable "region" { default = "us-east-1" }
provider "aws" { region = var.region }
variable "execution_role" { type = string }
variable "image_digest" { type = string }
variable "secret_arns" { type = map(string) }
variable "subnets" { type = list(string) }
variable "security_group" { type = string }
variable "upstream" { type = string }
variable "cluster" { type = string }
resource "aws_ecr_repository" "app" {
  name                 = "clientconnect"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
}
resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/clientconnect"
  retention_in_days = 14
}
resource "aws_ecs_task_definition" "app" {
  for_each                 = toset(["api", "worker", "migrate"])
  family                   = "clientconnect-${each.key}"
  cpu                      = "512"
  memory                   = "1024"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  execution_role_arn       = var.execution_role
  container_definitions = jsonencode([{
    name             = each.key
    image            = "${aws_ecr_repository.app.repository_url}@${var.image_digest}"
    essential        = true
    command          = each.key == "worker" ? ["python", "-m", "app.worker"] : each.key == "migrate" ? ["alembic", "upgrade", "head"] : ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
    portMappings     = each.key == "api" ? [{ containerPort = 8000 }] : []
    environment      = [{ name = "UPSTREAM_URL", value = var.upstream }]
    secrets          = [for k, v in var.secret_arns : { name = k, valueFrom = v }]
    logConfiguration = { logDriver = "awslogs", options = { "awslogs-region" = var.region, "awslogs-group" = aws_cloudwatch_log_group.app.name, "awslogs-stream-prefix" = each.key } }
  }])
}
variable "start_services" { default = false }
resource "aws_ecs_service" "app" {
  for_each        = toset(["api", "worker"])
  name            = "clientconnect-${each.key}"
  cluster         = var.cluster
  launch_type     = "FARGATE"
  task_definition = aws_ecs_task_definition.app[each.key].arn
  desired_count   = var.start_services ? 1 : 0
  network_configuration {
    subnets          = var.subnets
    security_groups  = [var.security_group]
    assign_public_ip = false
  }
}
