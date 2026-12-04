// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

import {ERC1967Proxy} from "@openzeppelin-contracts-5.6.0/proxy/ERC1967/ERC1967Proxy.sol";
import {OnChainLab} from "src/OnChainLab.sol";
import {LabNFT} from "src/NFT/LabNFT.sol";
import {OnChainLabFactory} from "src/factory/OnChainLabFactory.sol";
import {OclDerivationConfig} from "src/core/OclDerivationConfig.sol";
import {ERC6551Registry} from "src/core/ERC6551Registry.sol";
import {ERC7484Registry} from "src/ERC7484Registry/ERC7484Registry.sol";
import {RootValidator} from "src/modules/validator/RootValidator.sol";
import {AuthorityVersion, ContractSignature} from "../contracts/ExecutorAuthority.sol";
import {HandoffSuite} from "./HandoffFixture.sol";

contract UnusedEntryPoint {}

contract TokenAuthorityVersion is AuthorityVersion {
    LabNFT private immutable token;
    uint256 private immutable tokenId;

    constructor(LabNFT nft, uint256 id) {
        token = nft;
        tokenId = id;
    }

    function version() external view returns (uint64) {
        return token.sfvpAuthorityVersion(tokenId);
    }
}

abstract contract LabsImplementation is HandoffSuite {
    LabNFT private nft;
    OnChainLab private lab;
    uint256 private tokenId;

    function createAccount() internal override {
        LabNFT implementation = new LabNFT();
        nft = LabNFT(address(new ERC1967Proxy(address(implementation),
            abi.encodeCall(LabNFT.initialize, (address(this))))));
        ERC6551Registry accounts = new ERC6551Registry();
        ERC7484Registry modules = new ERC7484Registry();
        RootValidator validator = new RootValidator();
        OnChainLabFactory factory = new OnChainLabFactory(
            address(accounts), address(modules), address(nft), address(this),
            address(new UnusedEntryPoint()), address(validator), address(this), address(this)
        );
        OclDerivationConfig config = new OclDerivationConfig(
            address(accounts), factory.ROUTER(), address(nft), address(this)
        );
        config.setFactory(address(factory));
        nft.setDerivationConfig(address(config));
        factory.setDerivationConfig(address(config));
        nft.setMintFee(0);
        address executor;
        (executor, tokenId) = factory.mintAndCreateAccount(ownerA);
        require(executor == factory.accountOfToken(tokenId));
        lab = OnChainLab(payable(executor));
        require(lab.owner() == ownerA);
        account = ContractSignature(executor);
        provider = new TokenAuthorityVersion(nft, tokenId);
    }

    function transferAuthority(address from, address to) internal override {
        vm.prank(from);
        nft.transferFrom(from, to, tokenId);
        require(lab.owner() == to);
    }

    function accountDigest(bytes32 digest) internal view override returns (bytes32) {
        return keccak256(abi.encodePacked("\x19\x01", lab.DOMAIN_SEPARATOR(), digest));
    }
}

contract OnchainLabsTest is LabsImplementation {}
