terraform {
  required_version = ">= 1.5"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Local state on purpose: single user, no remote backend to pay for.
  # The state file contains the Speech key, so it is git-ignored.
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}
