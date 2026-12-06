# Image registries. A tag is a git commit and can never be moved to another image (IMMUTABLE).

resource "aws_ecr_repository" "images" {
  for_each             = toset(["api", "worker"])
  name                 = "trialsentinel-${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true                          # `terraform destroy` may delete pushed images (a demo project)
  image_scanning_configuration { scan_on_push = true } # known vulnerabilities reported per image
}

resource "aws_ecr_lifecycle_policy" "images" {
  for_each   = aws_ecr_repository.images
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the 10 newest images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
      action       = { type = "expire" }
    }]
  })
}
