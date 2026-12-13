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

variable "speech_sku" {
  description = "F0 = free tier with hard monthly caps (requests fail instead of billing). S0 = pay as you go. Only one F0 Speech resource is allowed per subscription."
  type        = string
  default     = "F0"

  validation {
    condition     = contains(["F0", "S0"], var.speech_sku)
    error_message = "speech_sku must be F0 or S0."
  }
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
