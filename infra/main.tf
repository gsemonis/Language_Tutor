resource "azurerm_resource_group" "main" {
  name     = "rg-${var.name}"
  location = var.location
}

# Short suffix so the Speech resource's subdomain is globally unique.
resource "random_string" "suffix" {
  length  = 5
  special = false
  upper   = false
}

resource "azurerm_cognitive_account" "speech" {
  name                = "${var.name}-speech-${random_string.suffix.result}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  kind                = "SpeechServices"
  # Free tier, fixed on purpose: hard monthly caps, so requests fail instead of
  # billing. Only one F0 Speech resource is allowed per subscription.
  sku_name              = "F0"
  custom_subdomain_name = "${var.name}-speech-${random_string.suffix.result}"

  # The app uses key auth (AZURE_SPEECH_KEY in .env).
  local_auth_enabled = true
}

resource "azurerm_consumption_budget_resource_group" "main" {
  name              = "budget-${var.name}"
  resource_group_id = azurerm_resource_group.main.id
  amount            = var.monthly_budget
  time_grain        = "Monthly"

  time_period {
    start_date = var.budget_start_date
  }

  notification {
    enabled        = true
    operator       = "GreaterThanOrEqualTo"
    threshold      = 50
    threshold_type = "Actual"
    contact_emails = var.budget_emails
  }

  notification {
    enabled        = true
    operator       = "GreaterThanOrEqualTo"
    threshold      = 100
    threshold_type = "Actual"
    contact_emails = var.budget_emails
  }

  notification {
    enabled        = true
    operator       = "GreaterThanOrEqualTo"
    threshold      = 100
    threshold_type = "Forecasted"
    contact_emails = var.budget_emails
  }
}
