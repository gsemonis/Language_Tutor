variable "subscription_id" {
  description = "Azure subscription ID (az account show --query id -o tsv)."
  type        = string
}

variable "location" {
  description = "Azure region. Needs neural TTS, speech to text and pronunciation assessment; centralus and eastus both have them."
  type        = string
  default     = "centralus"
}

variable "name" {
  description = "Base name for resources."
  type        = string
  default     = "langtutor"
}

variable "monthly_budget" {
  description = "Monthly budget in USD for the resource group. Alerts only; Azure budgets never stop spending."
  type        = number
  default     = 5
}

variable "budget_emails" {
  description = "Email addresses that receive budget alerts."
  type        = list(string)
}

variable "budget_start_date" {
  description = "First day of the month the budget starts, RFC3339 (e.g. 2026-12-01T00:00:00Z)."
  type        = string
}
