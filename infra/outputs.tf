output "speech_region" {
  value = azurerm_cognitive_account.speech.location
}

output "speech_endpoint" {
  value = azurerm_cognitive_account.speech.endpoint
}

output "speech_key" {
  value     = azurerm_cognitive_account.speech.primary_access_key
  sensitive = true
}
