// scripts/deploy.js
// Run: npx hardhat run scripts/deploy.js --network localhost

const { ethers } = require("hardhat");
const fs = require("fs");
const path = require("path");

async function main() {
  console.log("🚀 Deploying ImageNFT to local network...");

  const [deployer] = await ethers.getSigners();
  console.log(`📋 Deployer address : ${deployer.address}`);
  console.log(
    `💰 Deployer balance : ${ethers.formatEther(
      await ethers.provider.getBalance(deployer.address)
    )} ETH`
  );

  const ImageNFT = await ethers.getContractFactory("ImageNFT");
  const contract = await ImageNFT.deploy();
  await contract.waitForDeployment();

  const address = await contract.getAddress();
  console.log(`✅ ImageNFT deployed at: ${address}`);

  // ── Save deployment info to a JSON file in the shared directory ──
  const sharedDir = process.env.SHARED_DIR || "/shared";
  const deploymentInfo = {
    network: "localhost",
    contractAddress: address,
    deployedAt: new Date().toISOString(),
    deployer: deployer.address,
  };

  const outputPath = fs.existsSync(sharedDir)
    ? path.join(sharedDir, "deployment.json")
    : "deployment.json";

  fs.writeFileSync(
    outputPath,
    JSON.stringify(deploymentInfo, null, 2)
  );
  console.log(`📝 Deployment info saved to ${outputPath}`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
